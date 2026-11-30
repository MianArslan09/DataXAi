# ETL environment and compatibility qualification

## Qualification purpose

**November 30, 2026.** Volume 4.8 records which accounts can publish and read an immutable snapshot in the tested environment and whether a bound CSV or XLSX ingestion can proceed under its current parser recipe. The owner formally accepted Gate 1 on November 29, 2026. On November 30, PR #20 merged before the final independent Linux evidence review. Following that review, the owner formally accepted Gate 2 and closed Volume 4.8 within its verified scope and documented limitations.

## Supported verification scope

| Question | Evidence boundary |
| --- | --- |
| Can the parser read genuine snapshots while the filesystem denies changes? | Gate 1 used one disposable native Linux volume, separate unprivileged processes and synthetic CSV/XLSX inputs. It required no database or production data. |
| Does each adapter release the actual file on exit? | Gate 2 exercised normal, interrupted and malformed iteration with real files on Windows profile W and Linux profile L. |
| Can a bound ingestion proceed after its runtime changes? | Gate 2 compared OPEN and sealed ingestions in a guarded disposable application PostgreSQL database. Each test changed one reported version while running the actual completion service. |

SAFE denotes date interpretation. Business validation and downstream loading remain separately scoped. [Bound ingestion contract](etl-bound-completion.md) · [PostgreSQL fixture separation](SOURCE_DATABASE_CONFIGURATION.md#2026-11-30--postgresql-verification-scope)

## Gate 1 architecture and environment

The owner ran Docker Desktop 4.93.0 and Engine 29.8.1 with a Debian 13 Linux AMD64 container, a native ext4 Docker volume and WSL2 kernel `6.18.33.2-microsoft-standard-WSL2`. The process used Python 3.12.13, pandas 2.3.3, NumPy 2.5.5, openpyxl 3.1.5, Django 5.2.19 and SQLAlchemy 2.1.9. Gate 1 has its own runtime inventory.

Root provisioned the protected ancestor directories. Separate processes used publisher UID/GID `10001:10001`, parser UID/GID `10002:10002` and shared reader GID `10003`. The publisher owned the snapshot root with group 10003 and mode `2750`. Published objects used mode `0440`. The harness checked identity, supplementary groups, capabilities, no-new-privileges and the effective mount mode. A parser-owned scratch area outside the protected subtree held the replacement source and canary. [Qualification harness](../scripts/qualify_snapshot_environment.py)

## Gate 1 results and evidence provenance

**Formally owner accepted November 29, 2026.** All 47 cases passed with zero failures and zero implementation correction cycles. Production capture exercised file synchronization, atomic content-addressed hard-link publication, verified reuse of the original inode and directory synchronization. Full and interrupted CSV/XLSX reads checked expected content, ordering, traversal attestation and native descriptor release.

On the read-write mount the parser could read the snapshots, but protected writes, creation, deletion, renaming and replacement failed with `EACCES`. Meaningful chmod and chown attempts failed with `EPERM`. The cases covered the objects, snapshot root and protected ancestor entries, and rejected actual root, intermediate and digest-object symlink substitutions. The same parser-owned canary accepted a write on the read-write mount and returned `EROFS` on the read-only mount. Final checks preserved bytes, SHA-256, size, device/inode, ownership and mode.

| Evidence | Recorded identity or disposition |
| --- | --- |
| Disposable run UUID | `6f78507c-0129-480f-8aac-92bc3e872a4d` |
| Final canonical report SHA-256 | `518717db8711f7166caf8137de5aff8cc45b33f57f4a7bb513a2a36212eced78`. This digest identifies the canonical report inside the evidence set. The ZIP has a separate file identity. |
| Owner-retained archive | `C:\Users\Hp\Downloads\DataXAi_4.8_Gate1_Qualification_Evidence_6f78507c-0129-480f-8aac-92bc3e872a4d.zip` |
| Provenance | Independent examination covered all 25 JSON artifacts, report identity and the report hash chain. The owner reported successful targeted cleanup of the disposable Docker resources. |

## Gate 2 native resource verification

Following independent source review, both platforms ran six cases. Each format had two expected one-row batches. The normal case checked every cell, batch identity and exhaustion. The early case stopped after one batch with a live iterator. The malformed case entered the adapter and read both valid batches before the next read raised `MalformedSourceError`. The CSV had an unterminated quoted field and retained the pandas parser cause. The XLSX had a mismatched tag in a worksheet XML member and retained the XML parser cause.

Windows calibrated a zero-sharing `CreateFileW` probe against a deliberately held handle, required sharing violation 32 during traversal, then required successful exclusive reopening after context exit. Linux matched `/proc/self/fd` descriptors by device and inode, requiring zero before, at least one during and zero after traversal. Both probes retained the adapter's resource owners through the final check. [Native cleanup tests](../apps/etl/tests/test_source_failures.py)

## Gate 2 runtime compatibility matrix

| Format | OPEN, with a committed first batch | Sealed, with an existing receipt |
| --- | --- | --- |
| CSV | Python, pandas, NumPy separately (3) | Same three fields separately (3) |
| XLSX | Python, pandas, NumPy, openpyxl separately (4) | Same four fields separately (4) |

The production recipe binds the exact Python patch version and applicable library versions along with parser options. Each of the fourteen cases changed one runtime-provider field synthetically and compared the entire computed recipe. Both states required the specific incompatibility error before snapshot reopening or normal processing DML. The tests compared every row and column across `StagingIngestion`, `IngestionCompletionProof`, `StagingBatch`, `StagingRecord`, `TransformationAttempt`, `PipelineRun` and `TransformationRecordResult`. They separately checked raw SER-v1 data, positional lineage, SQL NULL payloads, snapshot bytes and execution accounting.

Scoped restoration of the original recipe let the OPEN ingestion complete under its original identity with the committed execution intact. Sealed acknowledgment returned the original receipt, preserved persisted state and required neither source reopening nor processing DML. Receipt-locking reads remain part of acknowledgment. A differing recipe rejects both resume and acknowledgment, even when both runtimes can process their own new ingestions. [Recipe and completion service](../apps/etl/ingestion_completion.py) · [PostgreSQL mismatch tests](../apps/etl/tests/test_coordinator_failures_postgres.py)

## Windows execution evidence

The owner ran the Windows selection on November 29. **20/20 new cases and 14/14 regressions passed in 29.134 seconds**, with zero failures, errors or skips. Independent review accepted the Windows evidence after checking exact JUnit identities, duplicates, omissions, failure children and suite totals. During this reconciliation Codex also matched the 34 XML identities and checked the suite runtime property against the retained preflight JSON.

| Imported component | Windows W | Linux L, both CI jobs |
| --- | --- | --- |
| OS / architecture | Windows AMD64 | Linux x86_64 |
| Python | 3.12.10 | 3.12.16 |
| pandas / NumPy | 2.3.3 / 2.5.3 | 2.3.3 / 2.5.5 |
| openpyxl | 3.1.5 | 3.1.5 |
| psycopg / psycopg-binary | 3.3.6 / 3.3.6 | 3.3.9 / 3.3.9 |
| psycopg implementation | binary | binary |
| SQLAlchemy / Django | 2.1.3 / 5.2.17 | 2.1.9 / 5.2.19 |
| python-dateutil | 2.9.0.post0 | 2.9.0.post0 |
| pytz / tzdata | 2026.5 / 2026.5 | 2026.6 / 2026.6 |
| et-xmlfile | 2.0.0 | 2.0.0 |

The owner retains `DataXAi_4.8_Gate2_W_05dea817854b42b6b1d82ef6b9153991.xml` and `DataXAi_4.8_Gate2_W_Runtime_20261129-233814.json` directly under `C:\Users\Hp\Downloads`. The XML file SHA-256 is **owner-reported** as `B7B55AB87FCE935FFA8D5230755763DAF5CCE37B7350587D4A834E9E5375050E`. Independent evidence review established the XML contents and accounting. No additional Windows execution is required.

## Linux execution evidence

The local Claude evidence archive contained the Gate 1 material and Windows files. Codex therefore read the original GitHub Actions test-job logs through authenticated read-only access and matched the exact node IDs in each run. The first mismatch case printed the runtime JSON between its node ID and its PASSED line. Both logs contained one result per required identity, all fourteen regressions passed, and neither selection had a required skip. The actual imported JSON in each job matches every field of profile L above.

After the Codex documentation report, ChatGPT independently retrieved and inspected both original test-job logs. Its review confirmed the 34 required passes in each run, the imported profile, suite totals, durations and identical skipped identities shown below. It also confirmed that lint, test and Docker build succeeded in both runs. The independent technical review found no acceptance-blocking issues.

| Run | New cases | Required regressions | Full backend pytest result | Duration |
| --- | ---: | ---: | --- | ---: |
| [PR #20 candidate job 141736615701](https://github.com/MianArslan09/DataXAi/actions/runs/46386027763/job/141736615701) | 20/20 | 14/14 | 1,563 passed, 0 failed, 43 skipped | 83.29 s |
| [Merged main job 141739696003](https://github.com/MianArslan09/DataXAi/actions/runs/46386914558/job/141739696003) | 20/20 | 14/14 | 1,563 passed, 0 failed, 43 skipped | 81.19 s |

The fourteen regressions covered pandas and read-only Excel cleanup (2), snapshot handle parity for both formats (2), CSV quoting across chunk boundaries (1), selected Excel worksheet order and header-only coverage (1), interrupted traversal without attestation (2), CSV/XLSX SER-v1 round trips (2), explicit DMY/MDY interpretation across batches (2), and committed unsealed execution and recovery after CSV/XLSX cleanup failure (2).

Both logs named the same 43 skips. The workflow omitted pytest's detailed skip-reason summary. Codex matched those identities to the merged fixture and marker definitions to identify 40 frozen serialization/replay cases requiring preserved Gate 3 or 4 checkouts, 2 staging-reader interoperability cases requiring the preserved Gate 2 checkout, and 1 Windows-only handle-conversion test on Linux. The two suites differed by 2.10 seconds in elapsed time. There was no discrepancy in required outcomes, skip identities or imported profile. [Serialization fixtures](../apps/etl/tests/test_serialization.py) · [Staging-reader fixtures](../apps/etl/tests/test_staging_reader.py) · [Windows-only marker](../apps/etl/tests/test_snapshot_failures.py)

## Git integration and CI references

The owner authored and committed technical candidate `6627b317457a31bb25fb288b6e3cb402b8d6500e` on parent `f65324f1a256ace42fed737fc8e988b560093f0e`. PR #20 merged on November 30 at 14:02:49 PKT as `f8d02e2baf4a183763a1ed2fac0a56ce3203ba2a`, with the baseline first parent and the technical candidate second parent. Candidate and merged main have identical Git tree `e44f1ff3f0005838d0388aedb7047747342f683e`. [PR #20](https://github.com/MianArslan09/DataXAi/pull/20)

The candidate job checked out GitHub's temporary PR merge `c2846dc917ee396f693796bc6d6a5c499c9199db`. The checkout log identifies the technical candidate and baseline. The post-merge job checked out `f8d02e2baf4a183763a1ed2fac0a56ce3203ba2a` itself. Lint, backend tests and Docker build passed in each run. [Candidate run 46386027763](https://github.com/MianArslan09/DataXAi/actions/runs/46386027763) · [Main run 46386914558](https://github.com/MianArslan09/DataXAi/actions/runs/46386914558)

| Technical path | Insertions | Reviewed pre-commit Windows working-file SHA-256 |
| --- | ---: | --- |
| `scripts/qualify_snapshot_environment.py` | 990 | `80b39280c25c5d6f1c64162452734cc02a5c0bd3bddf9e01363d0a9387d16968` |
| `apps/etl/tests/test_source_failures.py` | 192 | `79e78a0b108e600d51cc17b040c7a6bc7df48d11e059ad2eba914b3925d4bd3e` |
| `apps/etl/tests/test_coordinator_failures_postgres.py` | 158 | `1ab70e7125b1dfe40002364eba6cb33b62761566a74981cd90f15c1fc67d23cb` |

The technical diff totals 1,340 insertions and zero deletions. Production ETL services, migrations, dependency constraints and CI workflows retained their existing contents. The SHA-256 values identify reviewed Windows file bytes. Git uses its own blob and tree identities, and checkout line-ending conversion can change a working-file hash.

## Reproduction guidance

For an evidence review, start with the retained Gate 1 archive, Windows XML and runtime JSON, and the two Linux test jobs. Compare the reviewed candidate, exact case IDs, per-case results and process-reported versions. A successful build alone supplies no parser-access or runtime evidence.

For a separately authorized future Gate 1 qualification, use a fresh labelled native Linux volume, a read-only checkout, tiny fixtures, network-disabled containers and separate numeric identities. Follow the harness's `provision`, `inventory`, `publish`, `parse --mount-mode rw`, `parse --mount-mode ro` and `verify` sequence. Bind each phase to the same run UUID, inspected candidate and prior reports. Retain evidence outside the volume and restrict cleanup to that run's resources.

For future Gate 2 qualification, record imported versions first. Use a private temporary snapshot root and the guarded UUID-named disposable application PostgreSQL fixture. Require every native and mismatch parameter and focused regression to pass on the selected platform. If the runtime differs, obtain an owner decision on the proposed profile before claiming qualification. Current evidence requires no repeat run.

## Security, compatibility and durability limitations

Gate 1 establishes account separation on the tested ext4 Docker volume. Universal production isolation, deployment identities, resistance to privileged interference and Windows separate-account parser isolation remain unverified. Successful native file and directory synchronization leaves power-loss and crash durability unverified. Windows exclusive reopening addresses handle release only.

Gate 2 covers the observed profiles and the stated synthetic mismatches. The full dependency ranges and other operating systems and filesystems remain unqualified. Production parser binding, explicit recovery, SQL NULL outcomes, claim fencing and atomic receipt verification remain authoritative.

## Final status and remaining actions

**The owner formally accepted Gate 2 and closed Volume 4.8 on November 30, 2026, within its verified scope and documented limitations.** The independently verified technical merge preceded final independent Linux evidence reconciliation and the owner's decision. Documentation integration remains pending separate owner-controlled Git actions. Volume 4.9 is the next planned milestone. Its implementation requires separate owner authorization and an approved bounded plan. [Current project state](PROJECT_STATE.md#2026-11-30-reconciliation-of-volumes-47-and-48)
