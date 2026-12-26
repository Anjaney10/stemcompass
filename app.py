"""STEMCompass — Interactive Streamlit Hub for Global STEM Opportunities.

Reads canonical data/opportunities.csv via pure-Python helpers in src/.
Zero runtime web scraping and zero runtime geocoding.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from src import data_loader, exports, filters, map_utils

REPO_SLUG = data_loader.DEFAULT_REPO_SLUG

_FILTER_DEFAULTS: dict[str, Any] = {
    "f_keyword": "",
    "f_types": [],
    "f_degrees": [],
    "f_subjects": [],
    "f_regions": [],
    "f_countries": [],
    "f_modes": [],
    "f_statuses": [],
    "f_funding_only": False,
    "f_closing_soon": False,
    "f_sop": "Any",
    "f_lor": "Any",
    "f_prof": "Any",
}


st.set_page_config(
    page_title="STEMCompass — Global STEM Opportunities",
    page_icon="🧭",
    layout="wide",
)


@st.cache_data(ttl=3600)
def get_records() -> list[dict[str, Any]]:
    """Load and enrich the canonical opportunities dataset from disk."""
    return data_loader.load_opportunities(data_loader.DEFAULT_CSV_PATH)


def _init_state() -> None:
    if "shortlist_ids" not in st.session_state:
        st.session_state["shortlist_ids"] = set()
    for key, default in _FILTER_DEFAULTS.items():
        if key not in st.session_state:
            st.session_state[key] = list(default) if isinstance(default, list) else default


def _clear_filters() -> None:
    for key, default in _FILTER_DEFAULTS.items():
        st.session_state[key] = list(default) if isinstance(default, list) else default


def _toggle_shortlist(opp_id: str) -> None:
    shortlist: set[str] = st.session_state["shortlist_ids"]
    if opp_id in shortlist:
        shortlist.remove(opp_id)
    else:
        shortlist.add(opp_id)


def _to_table_df(
    records: list[dict[str, Any]],
    shortlist_ids: set[str],
    *,
    include_days_left: bool = False,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for r in records:
        deadline_display = r["deadline_date"] or r["deadline_cycle"] or "Check site"
        funding_display = r["stipend"] or r["funding_details"] or "See site"
        entry: dict[str, Any] = {
            "Saved": "⭐" if r["id"] in shortlist_ids else "",
            "Opportunity": r["title"],
            "Institute": r["institute"] or "—",
            "Type": r["type"],
            "Degrees": ", ".join(r["degree_list"]) or "—",
            "Subjects": ", ".join(r["subject_list"][:3]) or "—",
            "Country": r["country"] or "—",
            "Mode": r["mode"] or "—",
            "Deadline": deadline_display,
            "Status": r["deadline_status"] or "unknown",
            "Funding": funding_display,
            "Link Status": r["data_freshness"],
            "Official Link": r["url"],
        }
        if include_days_left:
            entry = {"Days Left": r["days_until_deadline"], **entry}
        rows.append(entry)
    return pd.DataFrame(rows)


def _render_table(
    records: list[dict[str, Any]],
    shortlist_ids: set[str],
    *,
    include_days_left: bool = False,
) -> None:
    df = _to_table_df(records, shortlist_ids, include_days_left=include_days_left)
    column_config: dict[str, Any] = {
        "Official Link": st.column_config.LinkColumn("Official Link", display_text="Open"),
    }
    if include_days_left:
        column_config["Days Left"] = st.column_config.NumberColumn("Days Left", format="%d d")
    st.dataframe(
        df,
        use_container_width=True,
        hide_index=True,
        column_config=column_config,
    )


def _render_detail_panel(
    records: list[dict[str, Any]],
    shortlist_ids: set[str],
) -> None:
    st.markdown("---")
    st.subheader("🔎 Opportunity Details")
    if not records:
        st.info("Adjust your filters to inspect opportunity details.")
        return

    by_id = {r["id"]: r for r in records}
    ordered_ids = [r["id"] for r in records]
    selected_id = st.selectbox(
        "Select an opportunity to inspect",
        options=ordered_ids,
        format_func=lambda oid: (
            f"{'⭐ ' if oid in shortlist_ids else ''}"
            f"{by_id[oid]['title']} ({by_id[oid]['country'] or 'Global'})"
        ),
        key="detail_selector",
    )
    opp = by_id[selected_id]

    title_col, btn_col1, btn_col2, btn_col3 = st.columns([5, 2, 2, 2])
    with title_col:
        st.markdown(f"### {opp['title']}")
        st.caption(
            f"{opp['institute'] or 'Multiple / Unspecified host'} · "
            f"{opp['type']} · Source: `{opp['source']}`"
        )
    with btn_col1:
        is_saved = opp["id"] in shortlist_ids
        st.button(
            "★ Remove Shortlist" if is_saved else "☆ Add to Shortlist",
            key=f"toggle_{opp['id']}",
            on_click=_toggle_shortlist,
            args=(opp["id"],),
            use_container_width=True,
        )
    with btn_col2:
        st.link_button("🔗 Apply / Official", opp["url"], use_container_width=True)
    with btn_col3:
        st.link_button(
            "🚩 Report Outdated",
            exports.build_report_issue_url(opp, repo_slug=REPO_SLUG),
            use_container_width=True,
        )

    c1, c2 = st.columns(2)
    with c1:
        loc_text = ", ".join(p for p in (opp["city"], opp["country"]) if p) or "Global / Multiple"
        region_text = f" ({opp['region']})" if opp["region"] else ""
        st.markdown(f"**Location:** {loc_text}{region_text}")
        st.markdown(f"**Precision:** `{opp['location_precision'] or 'unknown'}`")
        st.markdown(f"**Scope / Mode:** {opp['scope'] or '—'} / {opp['mode'] or '—'}")
        st.markdown(f"**Degree Levels:** {', '.join(opp['degree_list']) or '—'}")
        st.markdown(f"**Subjects:** {', '.join(opp['subject_list']) or '—'}")
        if opp["sub_discipline"]:
            st.markdown(f"**Sub-discipline:** {opp['sub_discipline']}")
        st.markdown(f"**Timeline:** {opp['timeline'] or '—'}")
        if opp["application_start"]:
            st.markdown(f"**Application Start:** {opp['application_start']}")
    with c2:
        dl_text = opp["deadline_date"] or "Not announced yet"
        if opp["days_until_deadline"] is not None:
            dl_text += f" ({opp['days_until_deadline']} days)"
        st.markdown(f"**Deadline Date:** {dl_text}")
        st.markdown(f"**Deadline Cycle:** {opp['deadline_cycle'] or '—'}")
        st.markdown(f"**Deadline Status:** `{opp['deadline_status'] or 'unknown'}`")
        st.markdown(f"**Stipend / Award:** {opp['stipend'] or '—'}")
        st.markdown(f"**Funding Details:** {opp['funding_details'] or '—'}")
        st.markdown(
            f"**SOP:** `{opp['sop_required'] or 'unknown'}` · "
            f"**LOR:** `{opp['lor_required'] or 'unknown'}` · "
            f"**Prof Acceptance:** `{opp['prof_acceptance_required'] or 'unknown'}`"
        )
        if opp["cgpa_cutoff"]:
            st.markdown(f"**CGPA Cutoff:** {opp['cgpa_cutoff']}")
        if opp["positions"]:
            st.markdown(f"**Positions:** {opp['positions']}")
        verified = opp["last_verified"] or "not yet checked"
        st.markdown(f"**Link Health:** `{opp['http_status'] or 'unchecked'}` (last verified: {verified})")

    if opp["eligibility"]:
        st.markdown(f"**Eligibility:** {opp['eligibility']}")
    if opp["description"]:
        st.markdown(f"**Description:** {opp['description']}")
    if opp["notes"]:
        st.info(f"**Notes:** {opp['notes']}")


def main() -> None:
    _init_state()
    records = get_records()
    options = data_loader.filter_options(records)
    shortlist_ids: set[str] = st.session_state["shortlist_ids"]

    # -------------------------- HEADER --------------------------
    head_left, head_right1, head_right2 = st.columns([6, 2, 1.5])
    with head_left:
        st.title("🧭 STEMCompass")
        st.markdown(
            "**Global interactive map of STEM scholarships, fellowships, internships, "
            "PhD programs & postdocs** — curated & refreshed via open automation."
        )
    with head_right1:
        st.link_button(
            "➕ Submit Opportunity",
            exports.build_submit_issue_url(repo_slug=REPO_SLUG),
            use_container_width=True,
        )
    with head_right2:
        if st.button("🔄 Reload Data", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

    # -------------------------- SIDEBAR FILTERS --------------------------
    st.sidebar.header("🔍 Filters")
    keyword = st.sidebar.text_input(
        "Keyword Search",
        placeholder="AI, physics, CERN, Germany...",
        key="f_keyword",
    )
    selected_types = st.sidebar.multiselect("Opportunity Type", options["types"], key="f_types")
    selected_degrees = st.sidebar.multiselect("Degree Level", options["degree_levels"], key="f_degrees")
    selected_subjects = st.sidebar.multiselect("STEM Subject", options["subjects"], key="f_subjects")
    selected_regions = st.sidebar.multiselect("Region", options["regions"], key="f_regions")
    selected_countries = st.sidebar.multiselect("Country", options["countries"], key="f_countries")
    selected_modes = st.sidebar.multiselect("Mode", options["modes"], key="f_modes")
    selected_statuses = st.sidebar.multiselect(
        "Deadline Status",
        options["deadline_statuses"],
        key="f_statuses",
    )
    funding_only = st.sidebar.checkbox("Funded / Paid stipend only", key="f_funding_only")
    closing_soon_only = st.sidebar.checkbox("Closing soon (≤ 60 days)", key="f_closing_soon")

    with st.sidebar.expander("Application Requirements"):
        tristate_opts = ["Any", "yes", "no", "varies", "unknown"]
        sop_choice = st.selectbox("SOP Required", tristate_opts, key="f_sop")
        lor_choice = st.selectbox("LOR Required", tristate_opts, key="f_lor")
        prof_choice = st.selectbox("Professor Acceptance Required", tristate_opts, key="f_prof")

    st.sidebar.button("Clear All Filters", on_click=_clear_filters, use_container_width=True)
    st.sidebar.markdown("---")
    st.sidebar.link_button(
        "➕ Submit Opportunity",
        exports.build_submit_issue_url(repo_slug=REPO_SLUG),
        use_container_width=True,
    )

    criteria = filters.FilterCriteria(
        types=tuple(selected_types),
        degree_levels=tuple(selected_degrees),
        subjects=tuple(selected_subjects),
        countries=tuple(selected_countries),
        regions=tuple(selected_regions),
        modes=tuple(selected_modes),
        funding_only=funding_only,
        deadline_statuses=tuple(selected_statuses),
        sop_required="" if sop_choice == "Any" else sop_choice,
        lor_required="" if lor_choice == "Any" else lor_choice,
        prof_acceptance_required="" if prof_choice == "Any" else prof_choice,
        closing_soon_only=closing_soon_only,
        keyword=keyword,
    )
    filtered = filters.filter_opportunities(records, criteria)
    kpis = data_loader.compute_kpis(filtered, shortlist_ids=shortlist_ids)

    # -------------------------- KPI ROW --------------------------
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Programs Shown", kpis["total"], delta=f"of {len(records)} total" if kpis["total"] != len(records) else None)
    m2.metric("Countries", kpis["countries"])
    m3.metric("Closing Soon (60d)", kpis["closing_soon"])
    m4.metric("Funded / Paid", kpis["funded"])
    m5.metric("Shortlisted", len(shortlist_ids))

    # -------------------------- TABS --------------------------
    tab_map, tab_soon, tab_global, tab_all, tab_shortlist = st.tabs(
        [
            "🌍 World Map",
            f"⏰ Closing Soon ({kpis['closing_soon']})",
            f"🌐 Global / Remote ({kpis['global_or_remote']})",
            f"📋 All Listings ({kpis['total']})",
            f"⭐ Shortlist ({len(shortlist_ids)})",
        ]
    )

    with tab_map:
        ctrl1, ctrl2, ctrl3 = st.columns([2, 2, 4])
        with ctrl1:
            cluster_enabled = st.toggle("Cluster nearby pins", value=False, key="map_cluster")
        with ctrl2:
            jitter_enabled = st.toggle(
                "Spread stacked city pins",
                value=True,
                disabled=cluster_enabled,
                key="map_jitter",
            )
        points = map_utils.prepare_map_points(
            filtered,
            cluster=cluster_enabled,
            apply_jitter=jitter_enabled,
        )
        if not points:
            st.warning(
                "No pinned locations match your current filters. "
                "Check the Global / Remote tab for worldwide or online programs."
            )
        else:
            map_df = pd.DataFrame(points)
            map_df["hover_html"] = map_df["hover_summary"].str.replace("\n", "<br>", regex=False)
            fig = px.scatter_map(
                map_df,
                lat="plot_lat",
                lon="plot_lon",
                color="type",
                size="marker_size",
                size_max=34 if cluster_enabled else 14,
                hover_name="title",
                custom_data=["hover_html"],
                zoom=1.25,
                center={"lat": 20.0, "lon": 10.0},
                map_style="open-street-map",
                height=580,
            )
            fig.update_traces(
                hovertemplate="<b>%{hovertext}</b><br>%{customdata[0]}<extra></extra>"
            )
            fig.update_layout(
                margin={"r": 0, "t": 10, "l": 0, "b": 0},
                legend={"orientation": "h", "yanchor": "bottom", "y": 1.01, "xanchor": "left", "x": 0},
            )
            st.plotly_chart(fig, use_container_width=True)
            unpinned = kpis["total"] - kpis["mappable"]
            with ctrl3:
                st.caption(
                    f"Showing **{kpis['mappable']}** pinned program(s) "
                    f"({'clustered' if cluster_enabled else 'individual'}). "
                    f"**{unpinned}** Global/Multiple program(s) appear in the *Global / Remote* tab."
                )

    with tab_soon:
        soon_rows = filters.closing_soon_opportunities(filtered)
        if not soon_rows:
            st.info(
                "No filtered opportunities have an exact verified deadline within the next 60 days. "
                "Many flagship entries list recurring annual windows (`recurring_estimate`) — "
                "check the *All Listings* tab and verify current cycle dates on official sites."
            )
        else:
            _render_table(soon_rows, shortlist_ids, include_days_left=True)

    with tab_global:
        global_rows = filters.global_or_remote_opportunities(filtered)
        if not global_rows:
            st.info("No Global, multi-country, or Online opportunities match your current filters.")
        else:
            _render_table(global_rows, shortlist_ids)

    with tab_all:
        if not filtered:
            st.warning("No opportunities match your current filters.")
        else:
            dl_col1, dl_col2, _ = st.columns([2, 2, 5])
            with dl_col1:
                st.download_button(
                    "⬇️ Export Filtered CSV",
                    data=exports.records_to_csv_bytes(filtered),
                    file_name="stemcompass_filtered.csv",
                    mime="text/csv",
                    use_container_width=True,
                )
            with dl_col2:
                has_exact = any(r["deadline_date"] for r in filtered)
                st.download_button(
                    "📅 Export Deadlines (.ics)",
                    data=exports.records_to_ics_bytes(filtered),
                    file_name="stemcompass_deadlines.ics",
                    mime="text/calendar",
                    disabled=not has_exact,
                    use_container_width=True,
                )
            _render_table(filtered, shortlist_ids)

    with tab_shortlist:
        saved_rows = [r for r in records if r["id"] in shortlist_ids]
        if not saved_rows:
            st.info(
                "Your shortlist is empty. Select any program in *Opportunity Details* below "
                "and click **☆ Add to Shortlist** to bookmark it and export CSV / `.ics` deadlines."
            )
        else:
            s1, s2, s3, _ = st.columns([2, 2, 2, 3])
            with s1:
                st.download_button(
                    "⬇️ Download Shortlist CSV",
                    data=exports.records_to_csv_bytes(saved_rows),
                    file_name="stemcompass_shortlist.csv",
                    mime="text/csv",
                    use_container_width=True,
                )
            with s2:
                has_exact_saved = any(r["deadline_date"] for r in saved_rows)
                st.download_button(
                    "📅 Download Deadlines (.ics)",
                    data=exports.records_to_ics_bytes(saved_rows),
                    file_name="stemcompass_shortlist.ics",
                    mime="text/calendar",
                    disabled=not has_exact_saved,
                    use_container_width=True,
                )
            with s3:
                if st.button("Clear Shortlist", use_container_width=True):
                    st.session_state["shortlist_ids"] = set()
                    st.rerun()
            if not any(r["deadline_date"] for r in saved_rows):
                st.caption(
                    "Note: `.ics` export activates when at least one shortlisted program "
                    "has an exact announced `deadline_date`."
                )
            _render_table(saved_rows, shortlist_ids)

    # -------------------------- DETAIL PANEL --------------------------
    _render_detail_panel(filtered, shortlist_ids)

    st.caption(
        "STEMCompass reads curated and automated open-source datasets from `data/opportunities.csv`. "
        "Always verify deadlines, funding, and eligibility on official program websites. "
        "Spot an error? Use **🚩 Report Outdated** above."
    )


if __name__ == "__main__":
    main()
