from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from backend.schemas import FactoryAnalyticsResponse

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary", response_model=FactoryAnalyticsResponse)
async def get_analytics_summary(request: Request) -> dict[str, Any]:
    db = request.app.state.db
    queue_repo = request.app.state.queue_repo

    cur = await db.conn.execute("SELECT status, COUNT(*) AS cnt FROM episodes GROUP BY status")
    totals_by_status = {row["status"]: int(row["cnt"]) for row in await cur.fetchall()}
    total_episodes = sum(totals_by_status.values())

    cur = await db.conn.execute("SELECT COUNT(*) AS cnt FROM channels WHERE status != 'archived'")
    ch_row = await cur.fetchone()
    total_channels = int(ch_row["cnt"]) if ch_row else 0

    cur = await db.conn.execute(
        "SELECT COALESCE(SUM(prompt_tokens), 0) AS pt, COALESCE(SUM(completion_tokens), 0) AS ct FROM episodes"
    )
    tok_row = await cur.fetchone()
    total_prompt_tokens = int(tok_row["pt"]) if tok_row else 0
    total_completion_tokens = int(tok_row["ct"]) if tok_row else 0

    cur = await db.conn.execute(
        "SELECT stage_name, AVG(duration_ms) AS avg_ms FROM episode_stage_runs WHERE status = 'completed' GROUP BY stage_name"
    )
    avg_stage_duration_ms = {
        row["stage_name"]: round(float(row["avg_ms"] or 0.0), 1) for row in await cur.fetchall()
    }

    cur = await db.conn.execute(
        """
        SELECT
            c.id AS channel_id,
            c.name AS channel_name,
            c.gate_policy AS gate_policy,
            COUNT(e.id) AS total_episodes,
            SUM(CASE WHEN e.status = 'completed' THEN 1 ELSE 0 END) AS completed_episodes,
            SUM(CASE WHEN e.status = 'awaiting_approval' THEN 1 ELSE 0 END) AS awaiting_approval,
            SUM(CASE WHEN e.status = 'failed' THEN 1 ELSE 0 END) AS failed_episodes
        FROM channels c
        LEFT JOIN episodes e ON e.channel_id = c.id
        WHERE c.status != 'archived'
        GROUP BY c.id
        ORDER BY c.created_at ASC
        """
    )
    channel_breakdown = [
        {
            "channel_id": row["channel_id"],
            "channel_name": row["channel_name"],
            "gate_policy": row["gate_policy"],
            "total_episodes": int(row["total_episodes"] or 0),
            "completed_episodes": int(row["completed_episodes"] or 0),
            "awaiting_approval": int(row["awaiting_approval"] or 0),
            "failed_episodes": int(row["failed_episodes"] or 0),
        }
        for row in await cur.fetchall()
    ]

    dlq_jobs = await queue_repo.list_jobs(status="failed", limit=50)

    return {
        "totals_by_status": totals_by_status,
        "total_episodes": total_episodes,
        "total_channels": total_channels,
        "total_prompt_tokens": total_prompt_tokens,
        "total_completion_tokens": total_completion_tokens,
        "avg_stage_duration_ms": avg_stage_duration_ms,
        "channel_breakdown": channel_breakdown,
        "dlq_jobs": dlq_jobs,
    }
