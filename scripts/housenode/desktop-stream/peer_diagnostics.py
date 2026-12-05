"""Bounded peer-leg measurements; no media or feedback policy changes."""
import time
from gi.repository import Gst, GLib


def plain(value):
    if isinstance(value, Gst.Structure):
        result = {}
        for i in range(value.n_fields()):
            key = value.nth_field_name(i)
            try:
                result[key] = plain(value.get_value(key))
            except TypeError:
                result[key] = value.to_string()
        return result
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    return str(value)


class PeerDiagnostics:
    def __init__(self, peer):
        self.peer = peer
        self.stages = {}
        self.feedback = {'in': {'pli': 0, 'fir': 0, 'nack': 0},
                         'out': {'pli': 0, 'fir': 0, 'nack': 0}}
        self.force_events = {}
        self.stats = {}
        self.attached = set()
        self.snapshot = {}
        for name in ('mysrc', 'peerq', 'payloader'):
            el = peer.pipeline.get_by_name(name)
            for direction in ('sink', 'src'):
                pad = el.get_static_pad(direction)
                if pad:
                    self.attach(pad, name + '.' + direction)
        GLib.timeout_add_seconds(5, self.tick)

    def attach(self, pad, key, rtcp=None):
        if key in self.attached:
            return
        self.attached.add(key)
        self.stages[key] = {'buffers': 0, 'bytes': 0, 'idr': 0}
        def probe(_pad, info):
            if info.type & Gst.PadProbeType.BUFFER_LIST:
                bl = info.get_buffer_list()
                buffers = [bl.get(i) for i in range(bl.length())]
            else:
                buffers = [info.get_buffer()]
            s = self.stages[key]
            for b in buffers:
                if b is None:
                    continue
                s['buffers'] += 1
                s['bytes'] += b.get_size()
                s['pts'] = b.pts
                s['at'] = time.monotonic()
                if key == 'mysrc.src' and not b.has_flags(Gst.BufferFlags.DELTA_UNIT):
                    s['idr'] += 1
                if rtcp:
                    data = b.extract_dup(0, b.get_size())
                    pos = 0
                    while pos + 4 <= len(data):
                        fmt, pt = data[pos] & 31, data[pos+1]
                        size = (int.from_bytes(data[pos+2:pos+4], 'big') + 1) * 4
                        if size < 4 or pos + size > len(data):
                            break
                        kind = ('pli' if pt == 206 and fmt == 1 else
                                'fir' if pt == 206 and fmt == 4 else
                                'nack' if pt == 205 and fmt == 1 else None)
                        if kind:
                            self.feedback[rtcp][kind] += 1
                        pos += size
            return Gst.PadProbeReturn.OK
        self.peer._probe_regs.append((pad, pad.add_probe(
            Gst.PadProbeType.BUFFER | Gst.PadProbeType.BUFFER_LIST, probe)))

    def tick(self):
        p = self.peer
        if p.dead:
            self.peer = None
            return False
        try:
            now = time.monotonic()
            clock = p.pipeline.get_clock()
            running = clock.get_time() - p.pipeline.get_base_time() if clock else None
            elements = {}
            it = p.pipeline.iterate_recurse()
            while True:
                status, el = it.next()
                if status != Gst.IteratorResult.OK:
                    break
                name = el.get_name()
                props = {}
                for prop in ('current-level-buffers', 'current-level-time', 'current-level-bytes',
                             'bitrate', 'sync', 'sync-to-first', 'ts-offset', 'stats'):
                    if el.find_property(prop):
                        props[prop] = plain(el.get_property(prop))
                if props:
                    elements[name] = props
                if el.get_factory() and el.get_factory().get_name() == 'rtpsession':
                    for padname, direction in (('recv_rtcp_sink', 'in'), ('send_rtcp_src', 'out')):
                        pad = el.get_static_pad(padname)
                        if pad:
                            self.attach(pad, name + '.' + padname, direction)
                if el.get_factory() and el.get_factory().get_name() == 'clocksync':
                    for direction in ('sink', 'src'):
                        pad = el.get_static_pad(direction)
                        if pad:
                            self.attach(pad, name + '.' + direction)
            enc = __import__('__main__').CAPTURE.enc_pipeline
            shared = {}
            if enc is not None:
                for name in ('shenc', 'brq', 'shsrc'):
                    el = enc.get_by_name(name)
                    if el is None:
                        continue
                    shared[name] = {prop: plain(el.get_property(prop))
                                    for prop in ('bitrate', 'gop-size', 'bframes', 'rc-lookahead',
                                                 'current-level-buffers', 'current-level-time')
                                    if el.find_property(prop)}
            self.snapshot = {'at': now, 'running_ns': running,
                             'stages': {k: dict(v) for k, v in self.stages.items()},
                             'feedback': {k: dict(v) for k, v in self.feedback.items()},
                             'force_events': dict(self.force_events), 'elements': elements,
                             'shared': shared, 'webrtc': self.stats}
            def changed(promise, *_args):
                try:
                    self.stats = plain(promise.get_reply())
                except Exception as exc:
                    self.stats = {'error': str(exc)}
            p.wb.emit('get-stats', None, Gst.Promise.new_with_change_func(changed, None, None))
        except Exception as exc:
            self.snapshot['error'] = str(exc)
        return True
