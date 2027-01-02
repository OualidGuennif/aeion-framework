---
type: Policy
title: "Cryptography"
description: "Allowed hash, signature and key choices, labeled stored values, what justifies changing a choice, and the crypto-check gate."
status: stable
review_after: 2027-06-30
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../tools/security/crypto-check
    title: "Added-line cryptography check"
  - resource: ../../tools/security/tests/test_crypto_check.py
    title: "Its regression tests"
---

# Cryptography

One choice per job, labeled stored values, and one rule for changing a choice.

## What to use

| Job | Use | Compatibility only, with an ADR | Never |
| --- | --- | --- | --- |
| Passwords | argon2id (at least 19 MiB, 2 iterations, 1 lane), stored as PHC string | bcrypt, scrypt, PBKDF2 for existing hashes | MD5, SHA-1, fast hashes, encryption |
| Random tokens | 128+ bits from the OS CSPRNG; store `sha256:<hex>` or HMAC-SHA-256; constant-time compare | | plaintext token, fast hash of a password |
| Signatures | ES384 for new code; Ed25519 or ES256 where the format names them | RSA signatures for a party that requires them | `alg: none`, SHA-1 signatures |
| Message authentication | HMAC-SHA-256 with one key per purpose | | MD5, SHA-1 |

- The verifier chooses the algorithm, never the token; refuse any algorithm outside the key's allowlist.
- A shared HMAC key never signs tokens another party merely verifies.
- A stored value names its algorithm (`sha256:<hex>`, `hmac-sha256:<key id>:<hex>`, PHC string, JWT `alg`/`kid`).
- Changing a stored scheme is a migration: allow old and new, write new, rehash/reissue on use, then remove the old label once no value uses it.

## What moves a choice

Only an attack on the full algorithm or an official recommendation (NIST, ANSSI, IETF/CFRG). Reduced-step cryptanalysis results change nothing by themselves. Blog posts, vendor notes or benchmarks are recorded but do not change the policy.

## The check on a change

`tools/security/crypto-check --diff BASE` (with `--worktree` for uncommitted/untracked files) reads only added lines and refuses:

- **C1:** forbidden algorithms such as MD5, SHA-1 and `alg: none`.
- **C2:** compatibility-only algorithms (RSA signatures/paddings, bcrypt, scrypt, PBKDF2) in files no ADR in `knowledge/decisions/` covers. An ADR lists the file or its folder in `sources` and names the algorithm.

A non-security use (cache key, accidental-corruption checksum) carries `crypto-check: <why>` on that line. Markdown and dependency lockfiles are skipped. The check reads one line at a time; manual review still checks algorithm labels, key ownership and multi-line allowlists.
