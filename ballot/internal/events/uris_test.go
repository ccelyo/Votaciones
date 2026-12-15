package events

import (
	"reflect"
	"testing"
)

func TestURIsPreferPluralAndTrim(t *testing.T) {
	got := URIs(" amqp://a:5672 , amqp://b:5672 ,, ", "amqp://legacy:5672")
	want := []string{"amqp://a:5672", "amqp://b:5672"}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("URIs() = %v, want %v", got, want)
	}
}

func TestURIsFallBackToSingular(t *testing.T) {
	got := URIs("", " amqp://legacy:5672 ")
	want := []string{"amqp://legacy:5672"}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("URIs() = %v, want %v", got, want)
	}
}

func TestNormalizeURIsAcceptsCommaSeparatedString(t *testing.T) {
	got := normalizeURIs([]string{"amqp://a:5672, amqp://b:5672"})
	want := []string{"amqp://a:5672", "amqp://b:5672"}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("normalizeURIs() = %v, want %v", got, want)
	}
}

func TestURIsEmpty(t *testing.T) {
	if got := URIs("", ""); len(got) != 0 {
		t.Fatalf("URIs() = %v, want empty", got)
	}
}
