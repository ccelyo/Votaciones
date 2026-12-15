package config

import (
	"reflect"
	"testing"
)

func TestLoadRabbitMQURIsPlural(t *testing.T) {
	t.Setenv("TALLY_RABBITMQ_URIS", " amqp://a:5672 , amqp://b:5672 ,, ")
	cfg, err := Load()
	if err != nil {
		t.Fatalf("Load() error = %v", err)
	}
	want := []string{"amqp://a:5672", "amqp://b:5672"}
	if !reflect.DeepEqual(cfg.RabbitMQURIs, want) {
		t.Fatalf("RabbitMQURIs = %v, want %v", cfg.RabbitMQURIs, want)
	}
}

func TestLoadRabbitMQURIsSingularFallback(t *testing.T) {
	t.Setenv("TALLY_RABBITMQ_URIS", "")
	t.Setenv("TALLY_RABBITMQ_URI", "amqp://legacy:5672")
	cfg, err := Load()
	if err != nil {
		t.Fatalf("Load() error = %v", err)
	}
	want := []string{"amqp://legacy:5672"}
	if !reflect.DeepEqual(cfg.RabbitMQURIs, want) {
		t.Fatalf("RabbitMQURIs = %v, want %v", cfg.RabbitMQURIs, want)
	}
}
