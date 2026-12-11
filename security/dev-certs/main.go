package main

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"errors"
	"fmt"
	"math/big"
	"net"
	"os"
	"path/filepath"
	"slices"
	"time"
)

type service struct {
	name     string
	dnsNames []string
	ips      []net.IP
}

// replicas es el número de réplicas con nombre propio (`<servicio>-1..N` en
// docker-compose.yml) de los servicios replicados del Prototipo 4. Todas las
// réplicas montan el mismo certificado, así que su SAN incluye el nombre lógico
// (que hoy es un alias de red y, con el balanceador, será el del LB) y el de cada réplica.
const replicas = 3

var loopback = []net.IP{net.ParseIP("127.0.0.1")}

// single crea un certificado para un servicio de un solo contenedor.
func single(name string) service {
	return service{name: name, dnsNames: []string{name, "localhost"}, ips: loopback}
}

// replicated crea un certificado compartido por `name-1..n`.
func replicated(name string, n int) service {
	names := []string{name}
	for i := 1; i <= n; i++ {
		names = append(names, fmt.Sprintf("%s-%d", name, i))
	}
	return service{name: name, dnsNames: append(names, "localhost"), ips: loopback}
}

var services = []service{
	single("waf"),
	single("platform"),
	replicated("gateway", replicas),
	replicated("identity", replicas),
	single("election"),
	single("ballot"),
	single("tally"),
	single("analytics"),
	single("notification"),
	// Componentes nuevos del Prototipo 4 (ver docs/plan-prototipos/04-Prototype.md).
	single("lb-gateway"),
	single("lb-identity"),
	single("redis"),
	single("consul"),
	replicated("rabbitmq", replicas),
	single("postgres-replica"),
	single("interop-adapter"),
	// Registro externo simulado (SOAP) del escenario de interoperabilidad.
	single("soap-registry"),
}

func main() {
	if err := generate(os.Getenv("CERTS_OUTPUT_DIR")); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func generate(root string) error {
	if root == "" {
		root = "/certs"
	}
	caCert, caKey, err := loadOrCreateCA(root)
	if err != nil {
		return err
	}
	for _, item := range services {
		if err := ensureLeaf(root, item, caCert, caKey); err != nil {
			return fmt.Errorf("create %s development certificate: %w", item.name, err)
		}
	}
	return nil
}

func loadOrCreateCA(root string) (*x509.Certificate, *ecdsa.PrivateKey, error) {
	certPath := filepath.Join(root, "ca-public", "ca.crt")
	keyPath := filepath.Join(root, "ca-private", "ca.key")
	if _, err := os.Stat(certPath); err == nil {
		certPEM, err := os.ReadFile(certPath)
		if err != nil {
			return nil, nil, err
		}
		keyPEM, err := os.ReadFile(keyPath)
		if err != nil {
			return nil, nil, err
		}
		certBlock, _ := pem.Decode(certPEM)
		keyBlock, _ := pem.Decode(keyPEM)
		if certBlock == nil || keyBlock == nil {
			return nil, nil, errors.New("invalid development CA PEM files")
		}
		cert, err := x509.ParseCertificate(certBlock.Bytes)
		if err != nil {
			return nil, nil, err
		}
		key, err := x509.ParseECPrivateKey(keyBlock.Bytes)
		if err != nil {
			return nil, nil, err
		}
		return cert, key, nil
	} else if !os.IsNotExist(err) {
		return nil, nil, err
	}

	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		return nil, nil, err
	}
	serial, err := randomSerial()
	if err != nil {
		return nil, nil, err
	}
	now := time.Now()
	template := &x509.Certificate{
		SerialNumber:          serial,
		Subject:               pkix.Name{CommonName: "Votaciones local development CA"},
		NotBefore:             now.Add(-time.Minute),
		NotAfter:              now.AddDate(5, 0, 0),
		KeyUsage:              x509.KeyUsageCertSign | x509.KeyUsageCRLSign | x509.KeyUsageDigitalSignature,
		BasicConstraintsValid: true,
		IsCA:                  true,
		MaxPathLen:            0,
	}
	der, err := x509.CreateCertificate(rand.Reader, template, template, &key.PublicKey, key)
	if err != nil {
		return nil, nil, err
	}
	cert, err := x509.ParseCertificate(der)
	if err != nil {
		return nil, nil, err
	}
	keyDER, err := x509.MarshalECPrivateKey(key)
	if err != nil {
		return nil, nil, err
	}
	if err := writePEM(certPath, "CERTIFICATE", der, 0o644); err != nil {
		return nil, nil, err
	}
	if err := writePEM(keyPath, "EC PRIVATE KEY", keyDER, 0o600); err != nil {
		return nil, nil, err
	}
	return cert, key, nil
}

func ensureLeaf(root string, item service, caCert *x509.Certificate, caKey *ecdsa.PrivateKey) error {
	certPath := filepath.Join(root, item.name, "tls.crt")
	keyPath := filepath.Join(root, item.name, "tls.key")
	if current, err := upToDate(certPath, keyPath, item, caCert); err != nil {
		return err
	} else if current {
		return nil
	}

	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		return err
	}
	serial, err := randomSerial()
	if err != nil {
		return err
	}
	now := time.Now()
	template := &x509.Certificate{
		SerialNumber: serial,
		Subject:      pkix.Name{CommonName: item.name},
		NotBefore:    now.Add(-time.Minute),
		NotAfter:     now.AddDate(1, 0, 0),
		KeyUsage:     x509.KeyUsageDigitalSignature | x509.KeyUsageKeyEncipherment,
		ExtKeyUsage:  []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth, x509.ExtKeyUsageClientAuth},
		DNSNames:     item.dnsNames,
		IPAddresses:  item.ips,
	}
	der, err := x509.CreateCertificate(rand.Reader, template, caCert, &key.PublicKey, caKey)
	if err != nil {
		return err
	}
	keyDER, err := x509.MarshalECPrivateKey(key)
	if err != nil {
		return err
	}
	if err := writePEM(certPath, "CERTIFICATE", der, 0o644); err != nil {
		return err
	}
	return writePEM(keyPath, "EC PRIVATE KEY", keyDER, 0o644)
}

// upToDate indica si el certificado existente sigue sirviendo: lo firmó la CA
// actual, tiene exactamente los SAN esperados y no vence en los próximos 30 días.
// Si no, se vuelve a emitir (por ejemplo, al agregar réplicas a un servicio).
func upToDate(certPath, keyPath string, item service, caCert *x509.Certificate) (bool, error) {
	certPEM, err := os.ReadFile(certPath)
	if os.IsNotExist(err) {
		return false, nil
	} else if err != nil {
		return false, err
	}
	if _, err := os.Stat(keyPath); os.IsNotExist(err) {
		return false, nil
	} else if err != nil {
		return false, err
	}
	block, _ := pem.Decode(certPEM)
	if block == nil {
		return false, nil
	}
	cert, err := x509.ParseCertificate(block.Bytes)
	if err != nil {
		return false, nil
	}
	if cert.CheckSignatureFrom(caCert) != nil {
		return false, nil
	}
	if time.Until(cert.NotAfter) < 30*24*time.Hour {
		return false, nil
	}
	if !slices.Equal(cert.DNSNames, item.dnsNames) {
		return false, nil
	}
	return slices.EqualFunc(cert.IPAddresses, item.ips, func(a, b net.IP) bool { return a.Equal(b) }), nil
}

func randomSerial() (*big.Int, error) {
	limit := new(big.Int).Lsh(big.NewInt(1), 128)
	return rand.Int(rand.Reader, limit)
}

func writePEM(path, kind string, der []byte, mode os.FileMode) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	return os.WriteFile(path, pem.EncodeToMemory(&pem.Block{Type: kind, Bytes: der}), mode)
}
