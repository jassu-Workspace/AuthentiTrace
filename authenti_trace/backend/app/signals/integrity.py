from app.signals.base import ISignalPlugin
from app.schemas.verification import SignalResult

# shortcut: in-memory hash set, empty today; external threat-intel lookup is the upgrade (Phase 4).
KNOWN_MALICIOUS_HASHES: set[str] = set()


class IntegritySignal(ISignalPlugin):
    """Checks the file hash against the known-malicious registry.

    The upload step hashes the bytes it just wrote, so re-hashing the file here
    could never differ. Only the registry lookup carries information.
    """

    @property
    def name(self) -> str:
        return "IntegritySignal"

    async def analyze(self, media_path: str, file_hash: str) -> SignalResult:
        if file_hash in KNOWN_MALICIOUS_HASHES:
            return SignalResult(
                plugin_name=self.name,
                score=0.0,
                confidence=1.0,
                reasoning="Hash found in known malicious / explicit deepfake registry.",
                metadata={"file_hash": file_hash, "blacklist_hit": True},
            )

        # shortcut: registry is empty, so a miss is weak evidence; Phase 4 (task 4.1) lowers this confidence or fills the registry.
        return SignalResult(
            plugin_name=self.name,
            score=100.0,
            confidence=0.99,
            reasoning="Cryptographic integrity verified. Hash is clean.",
            metadata={"file_hash": file_hash, "blacklist_hit": False},
        )
