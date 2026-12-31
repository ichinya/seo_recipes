#!/bin/sh
# Networkless container, one nginx worker and two loopback origins.
set -eu
cd /tmp
nginx -v
cat > proxy.conf <<'EOF'
pid /tmp/proxy.pid;
error_log /tmp/proxy.log;
worker_processes 1;
events {}
http {
    access_log off;
    client_body_temp_path /tmp/client;
    proxy_temp_path /tmp/proxy;
    fastcgi_temp_path /tmp/fastcgi;
    uwsgi_temp_path /tmp/uwsgi;
    scgi_temp_path /tmp/scgi;
    upstream local_pool {
        server 127.0.0.1:8101 max_fails=1 fail_timeout=2s;
        server 127.0.0.1:8102 max_fails=1 fail_timeout=2s;
    }
    upstream sessions {
        hash $cookie_demo consistent;
        server 127.0.0.1:8101 max_fails=1 fail_timeout=2s;
        server 127.0.0.1:8102 max_fails=1 fail_timeout=2s;
    }
    server { listen 127.0.0.1:8080 default_server; return 404; }
    server {
        listen 127.0.0.1:8080;
        server_name demo.test;
        add_header X-Robots-Tag noindex always;
        location = /deploying { return 503; }
        location = /stopped { return 503; }
        location = /private { return 401; }
        location = /affinity {
            proxy_next_upstream error timeout;
            proxy_connect_timeout 1s;
            proxy_pass http://sessions;
        }
        location / {
            proxy_next_upstream error timeout;
            proxy_connect_timeout 1s;
            proxy_pass http://local_pool;
        }
    }
}
EOF
origin() {
  cat > "$1.conf" <<EOF
pid /tmp/$1.pid;
error_log /tmp/$1.log;
worker_processes 1;
events {}
http {
  access_log off;
  client_body_temp_path /tmp/client;
  proxy_temp_path /tmp/proxy;
  fastcgi_temp_path /tmp/fastcgi;
  uwsgi_temp_path /tmp/uwsgi;
  scgi_temp_path /tmp/scgi;
  server { listen 127.0.0.1:$2; return 200 "$1"; }
}
EOF
  nginx -c "/tmp/$1.conf"
}
origin A 8101
origin B 8102
nginx -c /tmp/proxy.conf
probe() {
  wget -T 2 -t 1 -S -O /dev/null --header="Host: $1" "http://127.0.0.1:8080$2" 2>response || :
  grep -Eq "HTTP/1.[01] $3 " response
  if [ "$1" = demo.test ] && [ "$3" = 200 ]; then grep -qi 'X-Robots-Tag: noindex' response; fi
  echo "$1$2 $3"
}
sample() {
  for i in $(seq 1 "$1"); do
    wget -T 2 -t 1 -qO- --header='Host: demo.test' http://127.0.0.1:8080/ || exit 1
  done
}
probe unknown.test / 404
probe demo.test /stopped 503
probe demo.test /deploying 503
probe demo.test /private 401
probe demo.test / 200
both=$(sample 20)
echo "before=$both"
test "$(echo "$both" | tr -cd A | wc -c)" -eq 10
test "$(echo "$both" | tr -cd B | wc -c)" -eq 10
session() {
  wget -T 2 -t 1 -qO- --header='Host: demo.test' --header="Cookie: demo=$1" \
    http://127.0.0.1:8080/affinity
}
for key in $(seq 1 32); do
  if [ "$(session "$key")" = A ]; then break; fi
done
for i in $(seq 1 6); do test "$(session "$key")" = A; done
nginx -c /tmp/A.conf -s stop
sleep .3
after=$(sample 6)
echo "A stopped=$after"
test "$after" = BBBBBB
for i in $(seq 1 6); do test "$(session "$key")" = B; done
grep -q 'connect() failed' /tmp/proxy.log
origin A 8101
sleep 3
back=$(sample 6)
echo "recovered=$back"
case "$back" in *AB*|*BA*) ;; *) exit 1;; esac
test "$(session "$key")" = A
echo 'affinity=A x6, B x6, A'
