"""Offer validation and ownership of the one shared video rate."""

import hmac
import re


def offer_options(params):
    if not isinstance(params, dict) or not isinstance(params.get("sdp"), str) or not params["sdp"]:
        raise ValueError("offer SDP is required")
    fps = params.get("fps", 30)
    if type(fps) is not int or fps not in (30, 60):
        raise ValueError("fps must be 30 or 60")
    if "replace_pid" not in params and "replace_peer_token" not in params:
        return fps, None, None
    return fps, *peer_reference(params, "replace_pid")


def peer_reference(params, pid_field):
    if not isinstance(params, dict):
        raise ValueError("invalid peer reference")
    pid = params.get(pid_field)
    proof = params.get("replace_peer_token")
    if (type(pid) is not int or pid < 1 or not isinstance(proof, str)
            or len(proof) != 32 or any(c not in "0123456789abcdef" for c in proof)):
        raise ValueError("invalid replacement reference")
    return pid, proof


class RateConflict(Exception):
    pass


class SenderRates:
    """GLib owns these reservations, including offers still negotiating."""

    def __init__(self):
        self.peers = {}
        self.transition = None

    def authenticated_peer(self, pid, proof):
        peer = self.peers.get(pid)
        if peer is not None and not hmac.compare_digest(peer.replace_peer_token, proof):
            raise RateConflict("invalid peer reference")
        return peer

    def reserve(self, peer, pid, proof):
        old = self.authenticated_peer(pid, proof)
        if pid is not None and (old is None or old.dead):
            raise RateConflict("replacement reference expired")
        if self.transition:
            raise RateConflict("rate switch in progress")
        mode = peer.fps, peer.encoded_size
        if any((p.fps, p.encoded_size) != mode for p in self.peers.values() if p is not old):
            raise RateConflict("another viewer holds the current rate")
        if old is not None and (old.fps, old.encoded_size) != mode:
            self.transition = old, peer
        self.peers[peer.pid] = peer

    def release(self, peer):
        """Return the old viewer to resume when its replacement fails."""
        self.peers.pop(peer.pid, None)
        if self.transition and peer in self.transition:
            old, new = self.transition
            self.transition = None
            if peer is new and not old.dead:
                return old
        return None


class MediaClock:
    """A continuous 60 Hz timebase, including switches between 30 and 60."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.ticks = self.next_ns = 0

    def _advance(self, frames, fps):
        if fps == 30:
            # Preserve the deployed timestamp step, including IDR replay.
            self.next_ns += frames * 33_333_333
            self.ticks += 2 * frames
        else:
            start = (self.ticks * 1_000_000_000 + 59) // 60
            self.ticks += frames
            end = (self.ticks * 1_000_000_000 + 59) // 60
            self.next_ns += end - start

    def skip(self, elapsed_ns, fps):
        self._advance(elapsed_ns * fps // 1_000_000_000, fps)

    def stamp(self, buf, fps):
        buf.pts = buf.dts = self.next_ns
        self._advance(1, fps)
        buf.duration = self.next_ns - buf.pts


# H.264 Annex A, Table A-1. Maximum macroblocks per picture and per second.
LEVEL_LIMITS = {
    30: (1620, 40500), 31: (3600, 108000), 32: (5120, 216000),
    40: (8192, 245760), 41: (8192, 245760), 42: (8704, 522240),
    50: (22080, 589824), 51: (36864, 983040), 52: (36864, 2073600),
    60: (139264, 4177920), 61: (139264, 8355840), 62: (139264, 16711680),
}


def _video_section(sdp):
    sections = re.split(r"(?m)^m=", sdp.replace("\r", ""))
    if len(sections) < 2 or not sections[1].startswith("video "):
        return None
    media = sections[1].strip().splitlines()
    fields = media[0].split()
    if len(fields) < 4 or fields[1] == "0":
        return None
    return fields[3:], sections[0].splitlines(), media[1:]


def select_60(sdp, source, *, payload=None):
    """Accept a payload only if it can receive this exact native raster."""
    w, h = source
    if not (160 <= w <= 4096 and 64 <= h <= 4096) or w % 2 or h % 2:
        return None
    cols, rows = (w + 15) // 16, (h + 15) // 16
    blocks = cols * rows
    video = _video_section(sdp)
    if not video:
        return None
    pts, session, media = video
    direction = {"a=inactive", "a=sendonly", "a=recvonly", "a=sendrecv"}
    if {"a=inactive", "a=sendonly"}.intersection(direction.intersection(media) or session):
        return None
    attrs = media + session
    # Do not guess at RID or image-attribute restrictions.
    if any(line.startswith("a=imageattr:") or
           (line.startswith("a=rid:") and " recv" in line) for line in attrs):
        return None
    try:
        if any(not float(line[12:]) >= 60 for line in attrs if line.startswith("a=framerate:")):
            return None
        if any(int(line[5:]) < 8000 for line in attrs if line.startswith("b=AS:")):
            return None
        if any(int(line[7:]) < 8_000_000 for line in attrs if line.startswith("b=TIAS:")):
            return None
    except ValueError:
        return None
    mappings = {line.lower() for line in media}
    for pt in pts:
        if not pt.isdecimal() or not 0 <= int(pt) < 128:
            continue
        if payload is not None and int(pt) != payload:
            continue
        if f"a=rtpmap:{pt} h264/90000" not in mappings:
            continue
        fmt = next((line for line in media if line.startswith(f"a=fmtp:{pt} ")), "")
        params = dict(pair.strip().lower().split("=", 1) for pair in
                      fmt.partition(" ")[2].split(";") if "=" in pair)
        profile = params.get("profile-level-id", "")
        if (params.get("packetization-mode") != "1" or
                not re.fullmatch(r"[0-9a-f]{6}", profile) or
                not profile.startswith("42") or int(profile[2:4],16) & 3):
            continue
        level = int(profile[4:], 16)
        higher = params.get("max-recv-level", "")
        if params.get("level-asymmetry-allowed") == "1" and re.fullmatch(r"[0-9a-f]{4}", higher):
            level = max(level, int(higher[2:], 16))
        try:
            if any(not float(params.get(k, 60)) >= 60 for k in ("max-fr", "max-fps")):
                continue
            if int(params.get("max-br",8000)) < 8000:
                continue
            limit_fs, limit_mbps = LEVEL_LIMITS.get(level, (0, 0))
            max_fs = min(limit_fs, int(params.get("max-fs", limit_fs)))
            max_mbps = min(limit_mbps, int(params.get("max-mbps", limit_mbps)))
        except ValueError:
            continue
        if (blocks <= max_fs and blocks * 60 <= max_mbps and
                max(cols, rows) ** 2 <= 8 * limit_fs):
            return int(pt), source, level
    return None


def answer_60(sdp, pt, sps):
    """Change only the selected H.264 payload in the outgoing video m-line."""
    section = _video_section(sdp)
    if not section or str(pt) not in section[0] or "a=inactive" in section[2]:
        return None
    if f"a=rtpmap:{pt} h264/90000" not in {line.lower() for line in section[2]}:
        return None
    if not any(re.match(fr"a=fmtp:{pt} .*\bpacketization-mode=1\b", line, re.I)
               for line in section[2]):
        return None
    lines = sdp.splitlines(keepends=True)
    video = False
    for i, line in enumerate(lines):
        if line.startswith("m="):
            video = line.startswith("m=video ")
        if video and line.startswith(f"a=fmtp:{pt} "):
            lines[i], n = re.subn(r"\bprofile-level-id=[0-9a-f]{6}", "profile-level-id="+sps,
                                  line, flags=re.I)
            return "".join(lines) if n else None
    return None


def answer_30(sdp, pt, profile):
    """Advertise the actual SPS on the payload the 30 fps payloader uses."""
    video = _video_section(sdp)
    if video is None or str(pt) not in video[0]:
        return None
    rtp = f"a=rtpmap:{pt} h264/90000"
    if rtp not in {line.lower() for line in video[2]}:
        return None
    lines = sdp.splitlines()
    insertion = None
    in_video = False
    for i, line in enumerate(lines):
        if line.startswith("m="):
            in_video = line.startswith("m=video ")
        if not in_video:
            continue
        if line.lower() == rtp:
            insertion = i + 1
        elif line.startswith(f"a=fmtp:{pt} "):
            updated, n = re.subn(r"\bprofile-level-id=[0-9a-f]{6}",
                                 "profile-level-id=" + profile, line, flags=re.I)
            lines[i] = updated if n else line.rstrip(";") + ";profile-level-id=" + profile
            break
    else:
        lines.insert(insertion, f"a=fmtp:{pt} profile-level-id={profile}")
    return "\r\n".join(lines) + "\r\n"


def read_sps(buf):
    """Read the three RFC 6184 profile-level-id bytes from an Annex B SPS."""
    data = buf.extract_dup(0, min(buf.get_size(), 4096))
    for m in re.finditer(b"\x00\x00\x01(.)", data, re.DOTALL):
        if m[1][0] & 31 == 7 and m.end()+3 <= len(data):
            return data[m.end():m.end()+3].hex()
    return None
