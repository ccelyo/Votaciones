# Servidor de Consul de Espivota (Prototipo 4, confiabilidad 2: Service Discovery).
#
# Un solo nodo servidor: guarda el catálogo de instancias y ejecuta los health
# checks HTTPS de cada una. Las réplicas se registran solas (sidecar
# consul/registrar) y los balanceadores (lb/) leen de aquí solo las sanas.
#
# Solo escucha la API HTTPS (8501) con TLS mutuo: quien registra o consulta debe
# presentar un certificado de la CA local. HTTP, DNS y gRPC están apagados.

datacenter = "espivota"
node_name  = "consul"
server     = true
bootstrap_expect = 1

# Fija la dirección de discovery-net (docker-compose.yml): con el override de la UI
# el contenedor tiene una segunda red y Consul no sabría cuál usar.
bind_addr   = "10.89.75.2"
client_addr = "0.0.0.0"

ports {
  http     = -1
  https    = 8501
  dns      = -1
  grpc     = -1
  grpc_tls = -1
}

tls {
  defaults {
    ca_file         = "/run/ca/ca.crt"
    cert_file       = "/run/certs/tls.crt"
    key_file        = "/run/certs/tls.key"
    verify_incoming = true
    verify_outgoing = true
  }
  # Un solo servidor: no hay RPC entre servidores que verificar por nombre.
  internal_rpc {
    verify_server_hostname = false
  }
}

# Los health checks HTTPS presentan el certificado de Consul (SAN `consul`):
# los servicios exigen mTLS a todo cliente.
enable_agent_tls_for_checks = true

ui_config {
  enabled = true
}

disable_update_check = true
log_level = "INFO"
