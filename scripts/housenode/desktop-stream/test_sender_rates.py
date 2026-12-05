"""Test offer policy and the encoder/RTP clock without starting a service."""
import secrets
from types import SimpleNamespace
import unittest

from sender_rates import MediaClock, RateConflict, SenderRates, answer_60, offer_options, select_60


def peer(pid, fps):
    return SimpleNamespace(pid=pid, fps=fps, encoded_size=None, dead=False, replace_peer_token=secrets.token_hex(16))


class OptionsTests(unittest.TestCase):
    def test_legacy_and_explicit_rates(self):
        self.assertEqual(offer_options({"sdp": "offer"}), (30, None, None))
        for fps in (30, 60):
            self.assertEqual(offer_options({"sdp": "offer", "fps": fps}), (fps, None, None))

    def test_invalid_rate_or_sdp(self):
        for value in (None, False, "60", 59, 61, 60.5, [], {}):
            with self.assertRaises(ValueError):
                offer_options({"sdp": "offer", "fps": value})
        for params in (None, [], {}, {"sdp": ""}, {"sdp": 1}):
            with self.assertRaises(ValueError):
                offer_options(params)

    def test_reference_shape(self):
        proof = secrets.token_hex(16)
        for update in ({"replace_pid": 1}, {"replace_peer_token": proof},
                       {"replace_pid": True, "replace_peer_token": proof},
                       {"replace_pid": 1, "replace_peer_token": None}):
            with self.assertRaises(ValueError):
                offer_options(dict(sdp="offer", **update))
        # Keep proof values out of assertion output.
        fps, pid, supplied = offer_options(dict(sdp="offer", replace_pid=1, replace_peer_token=proof))
        self.assertEqual((fps, pid), (30, 1))
        self.assertTrue(supplied == proof)


class ReservationTests(unittest.TestCase):
    def setUp(self):
        self.rates = SenderRates()
        self.old = peer(1, 30)
        self.new = peer(2, 60)
        self.rates.reserve(self.old, None, None)

    def replace(self):
        self.rates.reserve(self.new, self.old.pid, self.old.replace_peer_token)

    def test_pending_offer_counts_and_equal_rates_share(self):
        self.rates.reserve(peer(3, 30), None, None)
        with self.assertRaises(RateConflict):
            self.replace()
        self.assertEqual(set(self.rates.peers), {1, 3})

    def test_stale_wrong_or_dead_owner(self):
        for pid in (1, 99):
            with self.assertRaises(RateConflict):
                self.rates.reserve(self.new, pid, secrets.token_hex(16))
        self.old.dead = True
        with self.assertRaises(RateConflict):
            self.replace()
        self.assertEqual(set(self.rates.peers), {1})

    def test_failed_replacement_rolls_back(self):
        self.replace()
        with self.assertRaises(RateConflict):
            self.rates.reserve(peer(3, 60), None, None)
        self.assertTrue(self.rates.release(self.new) is self.old)
        self.assertIsNone(self.rates.release(self.new))
        self.rates.reserve(peer(4, 30), None, None)

    def test_success_commits_only_when_old_peer_released(self):
        self.replace()
        self.assertIsNone(self.rates.release(self.old))
        self.rates.reserve(peer(3, 60), None, None)
        with self.assertRaises(RateConflict):
            self.rates.reserve(peer(4, 30), None, None)

    def test_idle_can_select_either_rate(self):
        self.rates.release(self.old)
        self.rates.reserve(self.new, None, None)
        self.rates.release(self.new)
        self.rates.reserve(self.old, None, None)



class CapabilityTests(unittest.TestCase):
    def offer(self, level="1f", extra="", media=""):
        return (f"v=0\r\nm=video 9 UDP/TLS/RTP/SAVPF 102\r\na=rtpmap:102 H264/90000\r\n"
                f"a=fmtp:102 packetization-mode=1;profile-level-id=42e0{level}{extra}\r\n{media}")

    def test_native_levels_and_no_resizing(self):
        for level, source in (("1f",(852,480)), ("20",(1280,720)), ("2a",(1920,1080)),
                              ("2a",(1080,1920)), ("34",(3840,2160))):
            self.assertEqual(select_60(self.offer(level), source)[1], source)
        for source in [(853,479),(7680,4320),(2,4096),(0,0),(1920,1080)]:
            self.assertIsNone(select_60(self.offer(), source))

    def test_invalid_or_constrained_offers(self):
        offer = self.offer()
        for bad in (offer.replace("mode=1","mode=0"),offer.replace("42e0","6400"),
                    offer.replace(" 9 "," 0 "), self.offer("16"), self.offer(extra=";max-br=1"),
                    self.offer(extra=";max-fs=0"),self.offer(extra=";max-mbps=100"),
                    self.offer(extra=";max-fr=30"),self.offer(media="a=framerate:30\r\n"),
                    self.offer(media="a=sendonly\r\n"),self.offer(media="b=TIAS:1000\r\n")):
            self.assertIsNone(select_60(bad,(1920,1080)))

    def test_native_raster_rejects_lower_limits(self):
        for extra in (";max-fs=3600", ";max-mbps=100000"):
            self.assertIsNone(select_60(self.offer("2a", extra), (1920,1080)))
        self.assertIsNone(select_60(self.offer("2a"), (1920,1080), payload=107))

    def test_payload_selection_and_answer_scope(self):
        offer = self.offer().replace("SAVPF 102","SAVPF 102 106")
        offer += "a=rtpmap:106 H264/90000\r\na=fmtp:106 packetization-mode=1;profile-level-id=42e02a\r\n"
        pt,_,_ = select_60(offer,(1920,1080))
        self.assertEqual(pt,106)
        fixed = answer_60(offer,pt,"42c02a")
        self.assertIn("profile-level-id=42e01f",fixed)
        self.assertIn("profile-level-id=42c02a",fixed)
        self.assertIsNone(answer_60(offer,107,"42c02a"))

    def test_same_rate_incompatible_geometry_does_not_disturb_viewer(self):
        rates = SenderRates()
        old, new = peer(1,60), peer(2,60)
        old.encoded_size, new.encoded_size = (1920,1080), (852,480)
        rates.reserve(old,None,None)
        with self.assertRaises(RateConflict):
            rates.reserve(new,None,None)
        self.assertEqual(set(rates.peers), {1})


class ClockTests(unittest.TestCase):
    def test_rtp_steps_remain_exact_across_rate_changes(self):
        clock = MediaClock()
        buf = SimpleNamespace()
        ns, rtp = 0, 0
        for fps in [30] * 53 + [60] * 157 + [30] * 31:
            clock.stamp(buf, fps)
            self.assertEqual((buf.pts, buf.dts), (ns, ns))
            self.assertLessEqual(abs(buf.pts * 90000 // 1_000_000_000 - rtp), 1)
            ns += buf.duration
            rtp += 90000 // fps

    def test_resumed_peer_clock_covers_gap_without_reset(self):
        clock = MediaClock()
        buf = SimpleNamespace()
        clock.stamp(buf, 30)
        clock.skip(2_012_000_000, 30)
        clock.stamp(buf, 30)
        self.assertEqual(buf.pts * 90000 // 1_000_000_000, 182999)


if __name__ == "__main__":
    unittest.main()
