"""Process-local monitor; only valid observations advance the address baseline."""
import copy
import threading
import time
import subprocess
from host_network import inventory, configured_interface

INTERVAL = 60


class NetworkMonitor:
    def __init__(self, collect=inventory, clock=lambda: int(time.time()*1000)):
        self.collect = collect
        self.clock = clock
        self.lock = threading.Lock()
        self.last = None
        self.baseline = None
        self.last_valid_at = None
        self.change = None
        self.recovered_at = None
        self.stop_event = threading.Event()

    def refresh(self):
        with self.lock:
            try:
                sample = self.collect()
            except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError, RecursionError):
                sample = {'interface': configured_interface(), 'interfaces': [], 'state': 'unknown',
                          'reason': 'query_failed', 'addresses': [], 'candidates': []}
            now = self.clock()
            if sample['state'] == 'normal':
                current = frozenset(sample['candidates'])
                if self.baseline is not None and self.baseline != current:
                    added, removed = current - self.baseline, self.baseline - current
                    kind = ('lost' if not current else 'restored' if not self.baseline else
                            'changed' if added and removed else 'added' if added else 'removed')
                    self.change = {'kind': kind, 'at': now, 'added': len(added), 'removed': len(removed)}
                if self.last is not None and self.last['state'] != 'normal':
                    self.recovered_at = now
                self.baseline = current
                self.last_valid_at = now
            # A missing/down interface or failed query is not a valid empty set.
            self.last = {**sample, 'checkedAt': now, 'lastValidAt': self.last_valid_at,
                         'lastChange': self.change, 'recoveredAt': self.recovered_at}
            return copy.deepcopy(self.last)

    def snapshot(self):
        with self.lock:
            if self.last is not None:
                return copy.deepcopy(self.last)
        # First request before the background worker starts.
        return self.refresh()

    def start(self):
        def worker():
            while not self.stop_event.is_set():
                self.refresh()
                self.stop_event.wait(INTERVAL)
        threading.Thread(target=worker, name='network-monitor', daemon=True).start()

    def stop(self):
        self.stop_event.set()


def public_snapshot(sample, reveal=False):
    """Never emit prior address sets, raw errors, or full IPs on default routes."""
    return {k: copy.deepcopy(sample[k]) for k in ('interface','interfaces','state','reason','checkedAt',
              'lastValidAt','lastChange','recoveredAt')} | {
        'candidateCount':len(sample['candidates']) if sample['state']=='normal' else None,
        'addresses': [{k:v for k,v in row.items() if reveal or k!='address'} for row in sample['addresses']],
        'revealed':reveal,
        'intervalSeconds':INTERVAL,
    }
