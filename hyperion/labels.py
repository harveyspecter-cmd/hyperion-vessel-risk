"""Readable names for model features."""
LABELS = {
    "age_years": "Age (years)", "flag_at_t": "Flag at scoring date", "n_flags_3y": "Flags used in 3 years",
    "n_names_3y": "Names used in 3 years", "days_since_identity_change": "Days since flag or name change",
    "n_gaps": "AIS gaps (12 months)", "n_gaps_24h": "AIS gaps over 24 h", "gap_hours_total": "AIS gap hours",
    "gap_hours_max": "Longest AIS gap (h)", "n_gaps_intentional": "Gaps flagged as likely intentional",
    "n_port_visits": "Port visits", "n_port_countries": "Port countries", "n_watch_port_visits":
    "Visits to sanctioned-jurisdiction ports", "share_watch_port_visits": "Share of such visits",
    "n_india_port_visits": "Indian port visits", "prior_detentions": "Prior detentions",
    "owner_fleet_size": "Owner fleet size (in sample)", "owner_peers_sanctioned": "Owner peers already sanctioned",
    "linked_company_sanction_peers": "Linked-company peers sanctioned", "log_gt": "Gross tonnage (log)",
    "gap_sat_reception_mean": "Satellite AIS reception before gaps", "sar_gaps_checked": "Gaps checked by radar",
    "sar_dark_detections": "Dark radar detections near gaps", "sar_any_dark": "Any dark detection near a gap",
    "news_articles": "News mentions (12 months)", "news_adverse": "Adverse news mentions",
    "company_fleet": "Linked company fleet size", "company_detentions_other": "Detentions of company's other vessels",
    "company_detention_rate": "Company detentions per other vessel", "company_sanctioned_before_t": "Linked company sanctioned",
    "company_india": "India-based linked company", "detentions_3y": "Detentions in last 3 years",
    "days_since_last_detention": "Days since last detention",
    "n_russia_port_visits": "Russian port visits", "n_iran_port_visits": "Iranian port visits",
    "port_stay_hours_median": "Median port stay (hours)", "n_encounters": "Encounters with other vessels",
    "encounters_hours": "Hours in encounters", "n_loitering": "Loitering events", "loitering_hours": "Hours loitering",
    "other_list_sanctioned_before_t": "Already on another sanctions list", "owner_peers_other_list": "Owner peers on other lists",
}
