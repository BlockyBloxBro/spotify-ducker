"""Version and update source.

UPDATE_REPO is the GitHub repository ("owner/name") that "Check for updates" looks at.
The GitHub build fills it in automatically. Leave it empty to turn update checks off entirely.

UPDATE_PUBKEY is the publisher's minisign public key (the base64 line from minisign.pub). When it is
set, an update is installed only if its .minisig signature was made with the matching secret key,
which lives on the publisher's own PC and never on GitHub. Empty means signatures aren't checked
yet (only the SHA-256 fingerprint is).
"""
__version__ = "0.5.1"
UPDATE_REPO = "BlockyBloxBro/spotify-ducker"
UPDATE_PUBKEY = "RWTaXw+hyA0W8ImrwBADDH9GMFkHT+fLhBjY+3cJ1PQbsJBS+gwIkHRw"   # AJ's minisign key, ID F0160DC8A10F5FDA
