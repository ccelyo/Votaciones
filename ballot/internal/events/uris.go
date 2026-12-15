package events

import "strings"

// URIs returns the AMQP candidates from the plural variable and falls back to
// the historical singular one. Empty entries are discarded.
func URIs(plural, singular string) []string {
	candidates := splitURIs(plural)
	if len(candidates) == 0 {
		candidates = splitURIs(singular)
	}
	return candidates
}

func splitURIs(value string) []string {
	var uris []string
	for _, item := range strings.Split(value, ",") {
		if item = strings.TrimSpace(item); item != "" {
			uris = append(uris, item)
		}
	}
	return uris
}

// normalizeURIs also accepts a comma-separated string in the variadic Dial
// helpers, so existing single-URI callers keep working.
func normalizeURIs(values []string) []string {
	var uris []string
	for _, value := range values {
		uris = append(uris, splitURIs(value)...)
	}
	return uris
}
