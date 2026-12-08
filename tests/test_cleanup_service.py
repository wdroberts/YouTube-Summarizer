import asyncio
import os
import time

import pytest

from src.services.cleanup_service import CleanupService

V = "abcdefghijk"


@pytest.fixture
def svc(tmp_path):
    return CleanupService(str(tmp_path), max_file_age_hours=24)


def touch(svc, vid=V, age_hours=0):
    paths = [svc.audio_dir / f"{vid}.mp3", svc.transcript_dir / f"{vid}.txt"]
    for p in paths:
        p.write_bytes(b"x" * 1024)
        t = time.time() - age_hours * 3600
        os.utime(p, (t, t))
    return paths


async def test_cleanup_video(svc):
    a, t = touch(svc)
    assert await svc.cleanup_video_files(V) == {"audio_deleted": True, "transcript_deleted": True}
    assert not a.exists() and not t.exists()


async def test_partial(svc):
    a, t = touch(svc)
    r = await svc.cleanup_video_files(V, cleanup_audio=False)
    assert r == {"audio_deleted": False, "transcript_deleted": True}
    assert a.exists() and not t.exists()


async def test_missing_files(svc):
    assert await svc.cleanup_video_files(V) == {"audio_deleted": False, "transcript_deleted": False}


async def test_rejects_path_traversal(svc, tmp_path):
    victim = tmp_path / "audio" / "x.mp3"
    victim.write_bytes(b"x")
    r = await svc.cleanup_video_files("../audio/x")
    assert r["audio_deleted"] is False and victim.exists()


async def test_old_files_only(svc):
    old = touch(svc, "oldoldoldol", age_hours=48)
    new = touch(svc, "newnewnewne", age_hours=1)
    assert await svc.cleanup_old_files() == {"audio_files_deleted": 1, "transcript_files_deleted": 1}
    assert not any(p.exists() for p in old) and all(p.exists() for p in new)


async def test_stats(svc):
    touch(svc)
    s = await svc.get_storage_stats()
    assert s["audio_files"] == 1 and s["transcript_files"] == 1
    assert s["total_size_mb"] == pytest.approx(2048 / 1048576, abs=1e-3)


async def test_stats_ignore_gitkeep(svc):
    (svc.audio_dir / ".gitkeep").write_text("")
    assert (await svc.get_storage_stats())["audio_files"] == 0


async def test_concurrent(svc):
    ids = [f"{c * 11}" for c in "abcde"]
    for i in ids:
        touch(svc, i)
    res = await asyncio.gather(*(svc.cleanup_video_files(i) for i in ids))
    assert all(r["audio_deleted"] and r["transcript_deleted"] for r in res)
    assert (await svc.get_storage_stats())["audio_files"] == 0
