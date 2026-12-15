package events

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"sync"
	"time"

	amqp "github.com/rabbitmq/amqp091-go"
)

const (
	amqpDialTimeout   = 5 * time.Second
	maxPublishAttempt = 4
)

// Publisher sends votes.cast to the votes.events topic exchange.
//
// It keeps every AMQP URI and rotates to the next one when a connection or a
// publish fails. A quorum queue only confirms a message once a majority of the
// nodes has it, so a confirmed vote is safe even if the node the publisher was
// connected to disappears afterwards.
type Publisher struct {
	uris     []string
	next     int
	conn     *amqp.Connection
	channel  *amqp.Channel
	confirms <-chan amqp.Confirmation
	exchange string
	mu       sync.Mutex
}

// Dial connects to the first reachable candidate and declares the durable
// votes.events exchange. It accepts one or more URIs (or a comma-separated
// string) so old single-URI callers keep working.
func Dial(values ...string) (*Publisher, error) {
	uris := normalizeURIs(values)
	if len(uris) == 0 {
		return nil, fmt.Errorf("rabbitmq: no AMQP URI configured")
	}
	publisher := &Publisher{uris: uris, exchange: VotesExchange}
	publisher.mu.Lock()
	defer publisher.mu.Unlock()
	if err := publisher.connectLocked(); err != nil {
		return nil, err
	}
	return publisher, nil
}

// VoteCast publishes one accepted ballot. The envelope (and therefore its
// event_id) is built once and reused across connection retries, so an
// ambiguous publish never turns into a second Analytics event.
func (p *Publisher) VoteCast(ctx context.Context, electionID string, at time.Time) error {
	if p == nil {
		return fmt.Errorf("rabbitmq publisher is not connected")
	}
	envelope, err := NewVoteCast(electionID, at)
	if err != nil {
		return err
	}
	body, err := json.Marshal(envelope)
	if err != nil {
		return fmt.Errorf("marshal votes.cast: %w", err)
	}

	p.mu.Lock()
	defer p.mu.Unlock()

	var lastErr error
	for attempt := 0; attempt < maxPublishAttempt; attempt++ {
		if attempt > 0 {
			if err := sleep(ctx, publishBackoff(attempt)); err != nil {
				return err
			}
		}
		if p.channel == nil || p.channel.IsClosed() || p.conn == nil || p.conn.IsClosed() {
			if err := p.connectLocked(); err != nil {
				lastErr = err
				continue
			}
		}
		if err := p.publishLocked(ctx, envelope, body); err != nil {
			if errors.Is(err, context.Canceled) || errors.Is(err, context.DeadlineExceeded) {
				return err
			}
			lastErr = err
			p.resetLocked()
			p.next++
			continue
		}
		return nil
	}
	if lastErr == nil {
		lastErr = fmt.Errorf("no AMQP node accepted the message")
	}
	return fmt.Errorf("publish votes.cast: %w", lastErr)
}

func (p *Publisher) connectLocked() error {
	p.resetLocked()
	if len(p.uris) == 0 {
		return fmt.Errorf("rabbitmq: no AMQP URI configured")
	}
	var lastErr error
	for attempt := 0; attempt < len(p.uris); attempt++ {
		uri := p.uris[p.next%len(p.uris)]
		dialer := &net.Dialer{Timeout: amqpDialTimeout}
		conn, err := amqp.DialConfig(uri, amqp.Config{
			Heartbeat: 10 * time.Second,
			Locale:    "en_US",
			Dial:      dialer.Dial,
		})
		if err != nil {
			lastErr = fmt.Errorf("dial rabbitmq: %w", err)
			p.next++
			continue
		}
		channel, err := conn.Channel()
		if err != nil {
			_ = conn.Close()
			lastErr = fmt.Errorf("open rabbitmq channel: %w", err)
			p.next++
			continue
		}
		if err := channel.ExchangeDeclare(p.exchange, "topic", true, false, false, false, nil); err != nil {
			_ = channel.Close()
			_ = conn.Close()
			lastErr = fmt.Errorf("declare exchange: %w", err)
			p.next++
			continue
		}
		if err := channel.Confirm(false); err != nil {
			_ = channel.Close()
			_ = conn.Close()
			lastErr = fmt.Errorf("enable publisher confirms: %w", err)
			p.next++
			continue
		}
		p.conn = conn
		p.channel = channel
		p.confirms = channel.NotifyPublish(make(chan amqp.Confirmation, 1))
		return nil
	}
	if lastErr == nil {
		lastErr = fmt.Errorf("no AMQP node reachable")
	}
	return lastErr
}

func (p *Publisher) publishLocked(ctx context.Context, envelope Envelope, body []byte) error {
	if err := p.channel.PublishWithContext(ctx, p.exchange, VoteCastType, false, false, amqp.Publishing{
		ContentType:  "application/json",
		DeliveryMode: amqp.Persistent,
		MessageId:    envelope.EventID,
		Type:         VoteCastType,
		AppId:        Producer,
		Timestamp:    envelope.OccurredAt,
		Body:         body,
	}); err != nil {
		return fmt.Errorf("publish: %w", err)
	}
	select {
	case confirm, ok := <-p.confirms:
		if !ok || !confirm.Ack {
			return fmt.Errorf("votes.cast was not confirmed by the broker")
		}
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}

// Close releases the channel and the connection.
func (p *Publisher) Close() error {
	if p == nil {
		return nil
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	p.resetLocked()
	return nil
}

func (p *Publisher) resetLocked() {
	if p.channel != nil {
		_ = p.channel.Close()
	}
	if p.conn != nil {
		_ = p.conn.Close()
	}
	p.channel = nil
	p.conn = nil
	p.confirms = nil
}

func publishBackoff(attempt int) time.Duration {
	delay := 100 * time.Millisecond << (attempt - 1)
	if delay > 2*time.Second {
		delay = 2 * time.Second
	}
	return delay
}

func sleep(ctx context.Context, delay time.Duration) error {
	timer := time.NewTimer(delay)
	defer timer.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-timer.C:
		return nil
	}
}
