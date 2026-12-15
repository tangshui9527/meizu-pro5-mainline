#!/bin/sh
# Run on the Pro 5 as root to verify Docker's kernel-facing requirements.
# This creates and removes one temporary Docker bridge network and one
# temporary RootlessKit/slirp4netns namespace; it does not alter daemon config.
set -eu

IMAGE=${IMAGE:-arm64v8/alpine:3.21}

fail() {
	echo "FAIL: $*" >&2
	exit 1
}
pass() {
	echo "PASS: $*"
}

[ "$(id -u)" = 0 ] || fail 'run as root'
[ -r /proc/config.gz ] || fail '/proc/config.gz is unavailable'
config=$(zcat /proc/config.gz)
for option in BPF_SYSCALL CGROUP_BPF TUN MEMCG MEMCG_V1; do
	printf '%s\n' "$config" | grep -qx "CONFIG_${option}=y" ||
		fail "CONFIG_${option} is not enabled"
done
grep -Eq '^memory[[:space:]].*[[:space:]]1$' /proc/cgroups ||
	fail 'memory controller is not registered'
pass 'BPF, TUN, and cgroup memory kernel options'

[ -c /dev/net/tun ] || fail '/dev/net/tun is missing'
[ "$(stat -c '%u:%g:%a' /dev/net/tun)" = '1000:1000:600' ] ||
	fail '/dev/net/tun must be owned by uid/gid 1000 with mode 0600'
pass '/dev/net/tun is available to dockertest with mode 0600'

docker info >/dev/null || fail 'rootful Docker is unavailable'
docker image inspect "$IMAGE" >/dev/null || fail "image is not cached: $IMAGE"
docker run --rm --network=none "$IMAGE" /bin/true ||
	fail 'Docker could not create a no-network container (cgroup/BPF check)'
pass 'rootful Docker created and removed a container'

network=pro5-kernel-check-$$
state_dir=/run/user/1000/pro5-slirp-check-$$
inner_script=/run/user/1000/pro5-slirp-check-$$.sh
cleanup() {
	docker network rm "$network" >/dev/null 2>&1 || true
	rm -f "$inner_script"
	rm -rf "$state_dir"
}
trap cleanup EXIT HUP INT TERM

docker network create --driver bridge "$network" >/dev/null ||
	fail 'Docker could not create a bridge network'
gateway=$(docker network inspect -f '{{(index .IPAM.Config 0).Gateway}}' "$network")
[ -n "$gateway" ] || fail 'Docker bridge has no IPv4 gateway'
docker run --rm --network="$network" "$IMAGE" ping -c 1 -W 2 "$gateway"
pass 'Docker bridge container reached its gateway'
docker network rm "$network" >/dev/null

id dockertest >/dev/null 2>&1 || fail 'dockertest account is missing'
install -d -o dockertest -g dockertest -m 0700 /run/user/1000
cat > "$inner_script" <<'INNER'
#!/bin/sh
set -eu
exec timeout 25s rootlesskit --state-dir="$PRO5_SLIRP_STATE_DIR" \
	--net=slirp4netns --disable-host-loopback --copy-up=/etc --copy-up=/run \
	--propagation=rslave /bin/sh -c \
	'ip -4 addr show dev tap0; ip -4 route show default | grep -q 10.0.2.2; ping -c 1 -W 2 10.0.2.2'
INNER
chown dockertest:dockertest "$inner_script"
chmod 0700 "$inner_script"
su -s /bin/sh dockertest -c \
	"PRO5_SLIRP_STATE_DIR='$state_dir' XDG_RUNTIME_DIR=/run/user/1000 '$inner_script'"
pass 'RootlessKit/slirp4netns created tap0 and reached its gateway'
