# consul-template del balanceador: vigila en Consul las instancias sanas de
# LB_SERVICE, regenera el upstream de nginx y le envía SIGHUP para recargar.
consul {
  address = "consul:8501"
  ssl {
    enabled     = true
    verify      = true
    server_name = "consul"
    ca_cert     = "/run/ca/ca.crt"
    cert        = "/run/certs/tls.crt"
    key         = "/run/certs/tls.key"
  }
  # Si Consul cae, nginx sigue con la última lista conocida y se reintenta sin fin.
  retry {
    enabled     = true
    attempts    = 0
    backoff     = "250ms"
    max_backoff = "5s"
  }
}

# Agrupa cambios muy seguidos (p. ej. tres réplicas que arrancan a la vez) en una
# sola recarga, sin retrasar más de 1 s la salida de una instancia caída.
wait {
  min = "200ms"
  max = "1s"
}

template {
  source      = "/etc/lb/upstream.ctmpl"
  destination = "/etc/nginx/stream.d/backend.conf"
  perms       = 0644
  command     = ["/usr/local/bin/lb-changed"]
}

# nginx corre como hijo de consul-template: arranca tras el primer render y recarga
# con SIGHUP (valida la configuración nueva y, si es inválida, conserva la anterior).
exec {
  command       = ["nginx", "-g", "daemon off;"]
  reload_signal = "SIGHUP"
  kill_signal   = "SIGQUIT"
  kill_timeout  = "10s"
}
