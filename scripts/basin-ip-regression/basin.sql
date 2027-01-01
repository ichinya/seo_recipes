-- NOTRUN: use only an isolated warehouse with this synthetic fixture.
-- Preserve event_id in the export; do not make the IP hash an event key.
SELECT event_id,
       ip_version(client_ip) AS ip_version,
       is_ipv4(client_ip) AS is_ipv4,
       is_ipv6(client_ip) AS is_ipv6,
       ip_is_private(client_ip) AS ip_is_private,
       ip_normalize(client_ip) AS ip_normalize,
       ip_in_cidr(client_ip, '10.1.2.3/8') AS in_v4,
       ip_in_cidr(client_ip, '2001:db8::/32') AS in_v6,
       CAST(xxh3(ip_normalize(client_ip)) AS VARCHAR) AS ip_hash_hint
FROM synthetic.ip_fixture
ORDER BY event_id;

-- Run these independently: each is expected to fail, not return false.
-- SELECT ip_in_cidr(client_ip, client_ip) FROM synthetic.ip_fixture;
-- SELECT ip_in_cidr(client_ip, NULL) FROM synthetic.ip_fixture;
-- SELECT ip_in_cidr(client_ip, '10.0.0.0/33') FROM synthetic.ip_fixture;
-- SELECT ip_in_cidr(client_ip, '10.0.0.0') FROM synthetic.ip_fixture;
