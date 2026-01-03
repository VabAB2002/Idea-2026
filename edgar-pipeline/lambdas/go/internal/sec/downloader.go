package sec

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"regexp"
	"strings"
	"time"

	"golang.org/x/time/rate"
)

// Downloader handles downloading SEC filings with rate limiting
type Downloader struct {
	httpClient  *http.Client
	userAgent   string
	rateLimiter *rate.Limiter
}

// DownloadedFile represents a downloaded file
type DownloadedFile struct {
	Filename    string
	Data        []byte
	ContentType string
	Size        int64
}

// FilingIndex represents the parsed index of a filing
type FilingIndex struct {
	Documents       []IndexDocument
	PrimaryDocument string
	TotalSize       int64
}

// IndexDocument represents a document from the filing index
type IndexDocument struct {
	Sequence    string
	Filename    string
	Type        string
	Size        int64
	Description string
	URL         string
}

// NewDownloader creates a new SEC downloader with rate limiting
// SEC allows 10 requests/second, we use 8 to be safe
func NewDownloader(userAgent string) *Downloader {
	return &Downloader{
		httpClient: &http.Client{
			Timeout: 120 * time.Second,
		},
		userAgent:   userAgent,
		rateLimiter: rate.NewLimiter(rate.Every(125*time.Millisecond), 1), // 8 req/sec
	}
}

// DownloadFilingIndex downloads and parses the filing index page
func (d *Downloader) DownloadFilingIndex(ctx context.Context, cik, accessionNumber string) (*FilingIndex, error) {
	// Wait for rate limiter
	if err := d.rateLimiter.Wait(ctx); err != nil {
		return nil, fmt.Errorf("rate limiter error: %w", err)
	}

	// Build the index URL
	accessionNoDashes := strings.ReplaceAll(accessionNumber, "-", "")
	indexURL := fmt.Sprintf(
		"https://www.sec.gov/Archives/edgar/data/%s/%s/%s-index.htm",
		strings.TrimLeft(cik, "0"),
		accessionNoDashes,
		accessionNumber,
	)

	// Download index page
	body, err := d.downloadURL(ctx, indexURL)
	if err != nil {
		return nil, fmt.Errorf("failed to download index: %w", err)
	}

	// Parse the index to extract document list
	index, err := parseFilingIndex(string(body), cik, accessionNoDashes)
	if err != nil {
		return nil, fmt.Errorf("failed to parse index: %w", err)
	}

	return index, nil
}

// DownloadFile downloads a single file from SEC
func (d *Downloader) DownloadFile(ctx context.Context, url string) (*DownloadedFile, error) {
	// Wait for rate limiter
	if err := d.rateLimiter.Wait(ctx); err != nil {
		return nil, fmt.Errorf("rate limiter error: %w", err)
	}

	data, err := d.downloadURL(ctx, url)
	if err != nil {
		return nil, err
	}

	// Extract filename from URL
	parts := strings.Split(url, "/")
	filename := parts[len(parts)-1]

	return &DownloadedFile{
		Filename:    filename,
		Data:        data,
		ContentType: getContentTypeFromFilename(filename),
		Size:        int64(len(data)),
	}, nil
}

func (d *Downloader) downloadURL(ctx context.Context, url string) ([]byte, error) {
	req, err := http.NewRequestWithContext(ctx, "GET", url, nil)
	if err != nil {
		return nil, fmt.Errorf("failed to create request: %w", err)
	}
	req.Header.Set("User-Agent", d.userAgent)
	req.Header.Set("Accept", "*/*")

	resp, err := d.httpClient.Do(req)
	if err != nil {
		return nil, fmt.Errorf("failed to download: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("unexpected status code: %d for URL: %s", resp.StatusCode, url)
	}

	body, err := io.ReadAll(resp.Body)
	if err != nil {
		return nil, fmt.Errorf("failed to read response: %w", err)
	}

	return body, nil
}

// Regex patterns for parsing filing index
var (
	tableRowRegex   = regexp.MustCompile(`(?i)<tr[^>]*>.*?</tr>`)
	tableCellRegex  = regexp.MustCompile(`(?i)<td[^>]*>(.*?)</td>`)
	linkRegex       = regexp.MustCompile(`(?i)<a[^>]*href="([^"]+)"[^>]*>([^<]*)</a>`)
	primaryDocRegex = regexp.MustCompile(`(?i)primary_doc\.xml|10-k\.htm|10-q\.htm|8-k\.htm|primary`)
)

func parseFilingIndex(html, cik, accessionNoDashes string) (*FilingIndex, error) {
	index := &FilingIndex{
		Documents: make([]IndexDocument, 0),
	}

	// Look for the document table
	rows := tableRowRegex.FindAllString(html, -1)
	baseURL := fmt.Sprintf("https://www.sec.gov/Archives/edgar/data/%s/%s/",
		strings.TrimLeft(cik, "0"), accessionNoDashes)

	for _, row := range rows {
		cells := tableCellRegex.FindAllStringSubmatch(row, -1)
		if len(cells) < 3 {
			continue
		}

		// Extract link from first cell
		linkMatch := linkRegex.FindStringSubmatch(cells[0][1])
		if len(linkMatch) < 3 {
			continue
		}

		filename := linkMatch[2]
		relativeURL := linkMatch[1]

		// Skip if it's a directory or doesn't look like a document
		if strings.HasSuffix(filename, "/") || filename == "" {
			continue
		}

		doc := IndexDocument{
			Filename: filename,
			URL:      resolveURL(baseURL, relativeURL),
		}

		// Extract description (usually in second cell)
		if len(cells) > 1 {
			doc.Description = stripHTML(cells[1][1])
		}

		// Extract type (usually in third cell)
		if len(cells) > 2 {
			doc.Type = stripHTML(cells[2][1])
		}

		index.Documents = append(index.Documents, doc)

		// Check if this is the primary document
		if primaryDocRegex.MatchString(filename) && index.PrimaryDocument == "" {
			index.PrimaryDocument = filename
		}
	}

	// If we didn't find documents from table, try to find the filing summary
	if len(index.Documents) == 0 {
		// Try FilingSummary.xml approach
		summaryURL := baseURL + "FilingSummary.xml"
		index.Documents = append(index.Documents, IndexDocument{
			Filename:    "FilingSummary.xml",
			URL:         summaryURL,
			Description: "Filing Summary",
		})
	}

	return index, nil
}

func resolveURL(baseURL, relativeURL string) string {
	if strings.HasPrefix(relativeURL, "http") {
		return relativeURL
	}
	if strings.HasPrefix(relativeURL, "/") {
		return "https://www.sec.gov" + relativeURL
	}
	return baseURL + relativeURL
}

func stripHTML(s string) string {
	// Simple HTML tag removal
	re := regexp.MustCompile(`<[^>]*>`)
	return strings.TrimSpace(re.ReplaceAllString(s, ""))
}

func getContentTypeFromFilename(filename string) string {
	lower := strings.ToLower(filename)
	switch {
	case strings.HasSuffix(lower, ".htm"), strings.HasSuffix(lower, ".html"):
		return "text/html"
	case strings.HasSuffix(lower, ".xml"):
		return "application/xml"
	case strings.HasSuffix(lower, ".txt"):
		return "text/plain"
	case strings.HasSuffix(lower, ".pdf"):
		return "application/pdf"
	case strings.HasSuffix(lower, ".jpg"), strings.HasSuffix(lower, ".jpeg"):
		return "image/jpeg"
	case strings.HasSuffix(lower, ".png"):
		return "image/png"
	case strings.HasSuffix(lower, ".gif"):
		return "image/gif"
	default:
		return "application/octet-stream"
	}
}
