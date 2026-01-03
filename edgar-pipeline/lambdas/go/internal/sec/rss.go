package sec

import (
	"encoding/xml"
	"fmt"
	"io"
	"net/http"
	"regexp"
	"strings"
	"time"
)

// RSSFeed represents the SEC EDGAR RSS feed
type RSSFeed struct {
	XMLName xml.Name   `xml:"feed"`
	Entries []RSSEntry `xml:"entry"`
}

// RSSEntry represents a single entry in the RSS feed
type RSSEntry struct {
	Title    string   `xml:"title"`
	Link     RSSLink  `xml:"link"`
	Summary  string   `xml:"summary"`
	Updated  string   `xml:"updated"`
	Category Category `xml:"category"`
	ID       string   `xml:"id"`
}

// RSSLink represents a link in the RSS entry
type RSSLink struct {
	Href string `xml:"href,attr"`
	Rel  string `xml:"rel,attr"`
	Type string `xml:"type,attr"`
}

// Category represents the form type category
type Category struct {
	Term  string `xml:"term,attr"`
	Label string `xml:"label,attr"`
}

// ParsedFiling contains extracted information from an RSS entry
type ParsedFiling struct {
	AccessionNumber string
	CIK             string
	CompanyName     string
	FormType        string
	FilingDate      string
	FilingURL       string
	IndexURL        string
}

// RSSClient fetches and parses SEC RSS feeds
type RSSClient struct {
	httpClient *http.Client
	userAgent  string
}

// NewRSSClient creates a new RSS client
func NewRSSClient(userAgent string) *RSSClient {
	return &RSSClient{
		httpClient: &http.Client{
			Timeout: 30 * time.Second,
		},
		userAgent: userAgent,
	}
}

// FetchLatestFilings fetches the latest filings from SEC RSS feed
func (r *RSSClient) FetchLatestFilings(count int) ([]ParsedFiling, error) {
	url := fmt.Sprintf(
		"https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=&company=&dateb=&owner=exclude&start=0&count=%d&output=atom",
		count,
	)
	return r.fetchFeed(url)
}

// FetchFormTypeFilings fetches filings of a specific form type
func (r *RSSClient) FetchFormTypeFilings(formType string, count int) ([]ParsedFiling, error) {
	url := fmt.Sprintf(
		"https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=%s&company=&dateb=&owner=exclude&start=0&count=%d&output=atom",
		formType, count,
	)
	return r.fetchFeed(url)
}

func (r *RSSClient) fetchFeed(url string) ([]ParsedFiling, error) {
	req, err := http.NewRequest("GET", url, nil)
	if err != nil {
		return nil, fmt.Errorf("failed to create request: %w", err)
	}
	req.Header.Set("User-Agent", r.userAgent)
	req.Header.Set("Accept", "application/atom+xml")

	resp, err := r.httpClient.Do(req)
	if err != nil {
		return nil, fmt.Errorf("failed to fetch RSS feed: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("unexpected status code: %d", resp.StatusCode)
	}

	// Use a decoder with charset reader for ISO-8859-1 support
	decoder := xml.NewDecoder(resp.Body)
	decoder.CharsetReader = func(charset string, input io.Reader) (io.Reader, error) {
		// SEC uses ISO-8859-1, which is mostly ASCII-compatible
		// For our purposes, we can treat it as UTF-8 since SEC content is mostly ASCII
		return input, nil
	}

	var feed RSSFeed
	if err := decoder.Decode(&feed); err != nil {
		return nil, fmt.Errorf("failed to parse RSS feed: %w", err)
	}

	filings := make([]ParsedFiling, 0, len(feed.Entries))
	for _, entry := range feed.Entries {
		if parsed, err := parseRSSEntry(entry); err == nil {
			filings = append(filings, parsed)
		}
	}

	return filings, nil
}

// Regex patterns for parsing RSS entries
var (
	accessionRegex  = regexp.MustCompile(`(\d{10}-\d{2}-\d{6})`)
	cikRegex        = regexp.MustCompile(`/cgi-bin/browse-edgar\?action=getcompany&CIK=(\d+)`)
	cikFromURLRegex = regexp.MustCompile(`/data/(\d+)/`)
)

func parseRSSEntry(entry RSSEntry) (ParsedFiling, error) {
	filing := ParsedFiling{
		FormType:  entry.Category.Term,
		FilingURL: entry.Link.Href,
	}

	// Extract accession number from URL or ID
	if matches := accessionRegex.FindStringSubmatch(entry.Link.Href); len(matches) > 1 {
		filing.AccessionNumber = matches[1]
	} else if matches := accessionRegex.FindStringSubmatch(entry.ID); len(matches) > 1 {
		filing.AccessionNumber = matches[1]
	}

	if filing.AccessionNumber == "" {
		return filing, fmt.Errorf("could not extract accession number")
	}

	// Extract CIK from URL
	if matches := cikFromURLRegex.FindStringSubmatch(entry.Link.Href); len(matches) > 1 {
		filing.CIK = strings.TrimLeft(matches[1], "0")
		// Pad to 10 digits
		filing.CIK = fmt.Sprintf("%010s", filing.CIK)
	}

	// Parse title for company name
	// Format: "FORM_TYPE - COMPANY_NAME (TICKER)" or similar
	titleParts := strings.SplitN(entry.Title, " - ", 2)
	if len(titleParts) > 1 {
		filing.CompanyName = strings.TrimSpace(titleParts[1])
		// Remove ticker if present
		if idx := strings.LastIndex(filing.CompanyName, " ("); idx > 0 {
			filing.CompanyName = filing.CompanyName[:idx]
		}
	}

	// Parse filing date from updated field
	if t, err := time.Parse(time.RFC3339, entry.Updated); err == nil {
		filing.FilingDate = t.Format("2006-01-02")
	}

	// Build index URL
	filing.IndexURL = buildIndexURL(filing.CIK, filing.AccessionNumber)

	return filing, nil
}

// buildIndexURL constructs the SEC index URL for a filing
func buildIndexURL(cik, accessionNumber string) string {
	// Remove dashes from accession number for URL
	accessionNoDashes := strings.ReplaceAll(accessionNumber, "-", "")
	return fmt.Sprintf(
		"https://www.sec.gov/Archives/edgar/data/%s/%s/%s-index.htm",
		strings.TrimLeft(cik, "0"),
		accessionNoDashes,
		accessionNumber,
	)
}
