"""Streamlit operator dashboard for ArgusAI.

Shows review history, severity distribution, verdict breakdown over time, and
allows manually triggering a review against any open PR (using your bearer
token).
"""

from __future__ import annotations

import os
from datetime import datetime

import httpx
import pandas as pd
import plotly.express as px
import streamlit as st

API_BASE = os.getenv("ARGUS_API_BASE", "http://localhost:8000")
TIMEOUT = 30.0

st.set_page_config(page_title="ArgusAI", page_icon=":eye:", layout="wide")


def _headers() -> dict[str, str]:
    tok = st.session_state.get("token")
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def _safe_json(r: httpx.Response) -> dict:
    """Decode a response body to JSON, falling back to a plain-text wrapper.

    Without this, a 502/504 HTML response from a load balancer (or any
    non-JSON error) would crash Streamlit with a JSONDecodeError.
    """
    try:
        body = r.json()
    except Exception:  # noqa: BLE001
        return {"detail": (r.text or "")[:500] or f"HTTP {r.status_code}"}

    if isinstance(body, dict):
        return body

    return {"detail": str(body)[:500]}


def api_login(email: str, password: str) -> tuple[bool, str]:
    try:
        with httpx.Client(base_url=API_BASE, timeout=TIMEOUT) as c:
            r = c.post(
                "/auth/token",
                data={"username": email, "password": password},
            )
    except httpx.HTTPError as exc:
        return False, f"Network error: {exc}"

    if r.status_code == 200:
        token = _safe_json(r).get("access_token")

        if not token:
            return False, "Login succeeded but no access_token returned"

        st.session_state["token"] = token
        st.session_state["email"] = email

        return True, "ok"

    return False, _safe_json(r).get("detail", "Login failed")


def api_register(
    email: str,
    password: str,
    full_name: str | None,
) -> tuple[bool, str]:
    try:
        with httpx.Client(base_url=API_BASE, timeout=TIMEOUT) as c:
            r = c.post(
                "/auth/register",
                json={
                    "email": email,
                    "password": password,
                    "full_name": full_name,
                },
            )
    except httpx.HTTPError as exc:
        return False, f"Network error: {exc}"

    if r.status_code == 201:
        return True, "ok"

    return False, _safe_json(r).get("detail", r.text)


def api_list() -> list[dict]:
    try:
        with httpx.Client(
            base_url=API_BASE,
            headers=_headers(),
            timeout=TIMEOUT,
        ) as c:
            r = c.get("/reviews")
    except httpx.HTTPError:
        return []

    if r.status_code != 200:
        return []

    try:
        body = r.json()
    except Exception:  # noqa: BLE001
        return []

    return body if isinstance(body, list) else []


def api_trigger(payload: dict) -> tuple[bool, dict]:
    try:
        with httpx.Client(
            base_url=API_BASE,
            headers=_headers(),
            timeout=TIMEOUT,
        ) as c:
            r = c.post("/reviews", json=payload)
    except httpx.HTTPError as exc:
        return False, {"detail": f"Network error: {exc}"}

    return r.status_code == 202, _safe_json(r)


def render_auth() -> None:
    st.markdown("## ArgusAI")
    st.caption("Multi-agent AI code reviewer & security auditor.")

    tab_login, tab_register = st.tabs(["Sign in", "Register"])

    with tab_login:
        with st.form("login"):
            email = st.text_input("Email")
            pw = st.text_input("Password", type="password")

            if st.form_submit_button(
                "Sign in",
                type="primary",
                use_container_width=True,
            ):
                ok, msg = api_login(email, pw)

                if ok:
                    st.rerun()
                else:
                    st.error(msg)

    with tab_register:
        with st.form("register"):
            email = st.text_input("Email", key="r_email")
            pw = st.text_input(
                "Password (8+ chars)",
                type="password",
                key="r_pw",
            )
            name = st.text_input("Full name (optional)", key="r_name")

            if st.form_submit_button(
                "Create account",
                use_container_width=True,
            ):
                ok, msg = api_register(email, pw, name or None)

                if ok:
                    st.success("Account created — sign in to continue.")
                else:
                    st.error(msg)


def render_history(items: list[dict]) -> None:
    if not items:
        st.info(
            "No reviews yet. Trigger one from the form above or "
            "open a PR on a connected repo."
        )
        return

    df = pd.DataFrame(items)

    df["created_at"] = pd.to_datetime(df["created_at"])
    df["completed_at"] = pd.to_datetime(
        df["completed_at"],
        errors="coerce",
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Reviews", len(df))

    col2.metric(
        "Blocking findings (sum)",
        int(df["blocking_count"].fillna(0).sum()),
    )

    col3.metric(
        "Findings (sum)",
        int(df["findings_count"].fillna(0).sum()),
    )

    completed = df[df["status"] == "completed"]

    if len(completed):
        med_minutes = (
            (
                completed["completed_at"]
                - completed["created_at"]
            )
            .dt.total_seconds()
            .median()
            / 60
        )

        col4.metric(
            "Median time to complete",
            f"{med_minutes:.1f} min",
        )
    else:
        col4.metric("Median time to complete", "—")

    st.markdown("### Recent reviews")

    st.dataframe(
        df[
            [
                "repo_full_name",
                "pr_number",
                "status",
                "verdict",
                "findings_count",
                "blocking_count",
                "created_at",
            ]
        ],
        use_container_width=True,
        hide_index=True,
    )

    verdict_counts = (
        df["verdict"]
        .fillna("pending")
        .value_counts()
        .rename_axis("verdict")
        .reset_index(name="count")
    )

    st.markdown("### Verdicts")

    fig = px.bar(
        verdict_counts,
        x="verdict",
        y="count",
    )

    st.plotly_chart(fig, use_container_width=True)


def render_trigger() -> None:
    st.markdown("### Trigger a review")

    with st.form("trigger"):
        repo = st.text_input(
            "Repo (OWNER/NAME)",
            placeholder="biswadeep-roy/example",
        )

        pr = st.number_input(
            "PR number",
            min_value=1,
            value=1,
            step=1,
        )

        head_sha = st.text_input(
            "Head SHA",
            value="HEAD",
        )

        base_sha = st.text_input(
            "Base SHA",
            value="HEAD~1",
        )

        installation_id = st.text_input(
            "Installation ID (optional)",
            value="",
        )

        if st.form_submit_button(
            "Run review",
            type="primary",
            use_container_width=True,
        ):
            payload = {
                "repo_full_name": repo,
                "pr_number": int(pr),
                "head_sha": head_sha,
                "base_sha": base_sha,
                "installation_id": (
                    int(installation_id)
                    if installation_id.strip()
                    else None
                ),
            }

            ok, body = api_trigger(payload)

            if ok:
                st.success(
                    f"Enqueued review {body.get('id')}"
                )
            else:
                st.error(body)


def main() -> None:
    if "token" not in st.session_state:
        render_auth()
        return

    st.sidebar.markdown("### ArgusAI")
    st.sidebar.caption(st.session_state.get("email", ""))

    page = st.sidebar.radio(
        "View",
        ["History", "Trigger"],
        label_visibility="collapsed",
    )

    st.sidebar.divider()

    if st.sidebar.button(
        "Sign out",
        use_container_width=True,
    ):
        st.session_state.clear()
        st.rerun()

    if page == "History":
        render_history(api_list())
    else:
        render_trigger()
        st.divider()
        render_history(api_list())


if __name__ == "__main__":
    main()