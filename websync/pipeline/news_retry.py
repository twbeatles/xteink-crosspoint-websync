"""Local recovery for generated news EPUBs, behind the experimental setting."""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
from pathlib import Path

from websync.backup.atomic_io import (
    JsonReadError,
    read_json_checked,
    write_json_atomic,
)
from websync.i18n import t
from websync.pipeline.upload_results import collect_mark_entries_from_triples
from websync.upload.device_client import X3DeviceClient
from websync.upload.device_ids import group_articles_by_pending_targets
from websync.upload.errors import DeviceClientError

MAX_JOBS = 20
MAX_AGE = 7 * 24 * 60 * 60

logger = logging.getLogger("websync.pipeline.news_retry")


def _fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _valid_job(job: object) -> bool:
    if not isinstance(job, dict):
        return False
    strings = ("file", "output", "digest", "device_id", "host", "directory", "mode")
    if not all(isinstance(job.get(key), str) and job[key] for key in strings):
        return False
    return (
        type(job.get("created")) is int
        and isinstance(job.get("articles"), list)
        and bool(job["articles"])
        and all(
            isinstance(row, list)
            and len(row) == 3
            and bool(row[0])
            and all(isinstance(value, str) for value in row)
            for row in job["articles"]
        )
    )


class NewsRetryStore:
    def __init__(self, path: str):
        self.path = path

    def read(self) -> list[dict]:
        try:
            payload = read_json_checked(self.path)
        except JsonReadError as exc:
            self._quarantine(f"unreadable: {exc}")
            return []
        if payload is None:
            return []
        jobs = payload.get("jobs") if isinstance(payload, dict) else None
        if (
            not isinstance(payload, dict)
            or payload.get("version") != 1
            or not isinstance(jobs, list)
            or not all(_valid_job(job) for job in jobs)
        ):
            self._quarantine("schema mismatch")
            return []
        cutoff = int(time.time()) - MAX_AGE
        return [job for job in jobs[-MAX_JOBS:] if job["created"] >= cutoff]

    def _quarantine(self, reason: str) -> None:
        """Preserve a damaged store beside the original and start fresh.

        The retry job must never fail permanently because of one bad file:
        keep the evidence for diagnosis and continue with an empty list.
        """
        try:
            src = Path(self.path)
            dest = src.with_name(f"{src.name}.corrupt.{uuid.uuid4().hex}.json")
            src.rename(dest)
            logger.warning(t("pipeline.news_retry_quarantined", path=str(dest)))
        except OSError as exc:
            logger.warning(t("pipeline.news_retry_quarantine_failed", error=exc))

    def _write(self, jobs: list[dict]) -> None:
        write_json_atomic(self.path, {"version": 1, "jobs": jobs[-MAX_JOBS:]})

    def remember(
        self,
        path: str,
        articles: list[tuple[str, str, str]],
        targets: list[dict],
        remote_dir: str,
        history_mode: str,
    ) -> None:
        targets = [target for target in targets if target.get("id")]
        if not targets or not articles:
            return
        file = Path(path)
        if file.is_symlink() or file.suffix.lower() != ".epub":
            return
        jobs = self.read()
        file = file.resolve(strict=True)
        digest = _fingerprint(file)
        for target in targets:
            job = {
                "file": file.name,
                "output": str(file.parent),
                "digest": digest,
                "device_id": target["id"],
                "host": target["ip"],
                "directory": remote_dir,
                "mode": history_mode,
                "created": int(time.time()),
                "articles": [list(row) for row in articles],
            }
            identity = ("file", "output", "device_id", "host", "directory")
            jobs = [
                old for old in jobs if any(old[key] != job[key] for key in identity)
            ]
            jobs.append(job)
        self._write(jobs)

    def retry(self, service, history_mode: str) -> dict[str, int]:
        jobs = self.read()
        targets = service.uploader._build_target_list()
        output = Path(service.epub_builder.output_dir).resolve()
        client = X3DeviceClient(service.uploader.x3_ip)
        summary = {"sent": 0, "blocked": 0, "already_sent": 0}
        uploader = service.uploader
        previous_cancel = uploader.cancel_requested
        previous_retries = uploader.max_retries
        uploader.cancel_requested = service.is_cancel_requested
        # One explicit attempt per device. A missing response is ambiguous.
        uploader.max_retries = 0
        try:
            for job in list(jobs):
                if service.is_cancel_requested():
                    break
                state = self._retry_one(job, service, targets, output, history_mode, client)
                summary[state] += 1
                if state in ("sent", "already_sent"):
                    jobs.remove(job)
                    self._write(jobs)
        finally:
            uploader.max_retries = previous_retries
            uploader.cancel_requested = previous_cancel
        return summary

    def _retry_one(self, job, service, targets, output, history_mode, client) -> str:
        matches = [
            target
            for target in targets
            if target.get("id") == job["device_id"] and target["ip"] == job["host"]
        ]
        if (
            len(matches) != 1
            or history_mode != job["mode"]
            or service.uploader.remote_dir != job["directory"]
            or str(output) != job["output"]
        ):
            return "blocked"
        target = matches[0]
        articles = [{"url": url} for url, _site, _title in job["articles"]]
        checks = service.db.history_checks(row[0] for row in job["articles"])
        pending = group_articles_by_pending_targets(
            *checks, articles, matches, history_mode=history_mode
        )
        if not pending:
            return "already_sent"
        if pending[0][1] != articles:
            return "blocked"

        name = job["file"]
        if "/" in name or "\\" in name or Path(name).suffix.lower() != ".epub":
            return "blocked"
        file = output / name
        host = target["ip"]
        try:
            if (
                file.is_symlink()
                or not file.is_file()
                or file.resolve().parent != output
            ):
                return "blocked"
            remote_name = service.uploader._sanitize_filename(str(file)).casefold()
            entries = client.list_files(job["directory"], ip=host)
            if any(entry["name"].casefold() == remote_name for entry in entries):
                return "blocked"
            if service.is_cancel_requested() or _fingerprint(file) != job["digest"]:
                return "blocked"
        except (OSError, DeviceClientError):
            return "blocked"
        result = service.uploader.upload_to_targets(str(file), only_ips=[host])
        if result.get(host) is not True:
            return "blocked"
        marks = collect_mark_entries_from_triples(
            result,
            job["articles"],
            is_synced_for_device=checks[0],
            ip_to_history_key={host: target["history_key"]},
        )
        service.db.mark_synced_many(marks)
        return "sent"
