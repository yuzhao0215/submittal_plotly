import os
import pandas as pd
from datetime import date, datetime

import dash
from dash import Dash, dcc, html, Input, Output, State, dash_table, no_update
import plotly.express as px

DATA_PATH = "submittals.csv"

STATUSES = [
    "Draft",
    "Submitted",
    "Under Review",
    "Approved",
    "Approved as Noted",
    "Revise & Resubmit",
    "Rejected",
]

BALL_IN_COURT = ["GC", "Subcontractor", "Engineer", "Architect", "Owner"]


def parse_date(x):
    if x in (None, "", pd.NA):
        return pd.NaT
    try:
        return pd.to_datetime(x).date()
    except Exception:
        return pd.NaT


def load_data() -> pd.DataFrame:
    if not os.path.exists(DATA_PATH):
        df = pd.DataFrame(
            columns=[
                "spec_section",
                "submittal_no",
                "title",
                "trade",
                "vendor",
                "date_submitted",
                "due_date",
                "returned_date",
                "status",
                "ball_in_court",
                "revision",
                "notes",
                "file_url",
            ]
        )
        df.to_csv(DATA_PATH, index=False)

    df = pd.read_csv(DATA_PATH, dtype=str).fillna("")
    # normalize dates to YYYY-MM-DD strings for editing consistency
    for c in ["date_submitted", "due_date", "returned_date"]:
        df[c] = df[c].apply(lambda v: "" if v == "" else str(pd.to_datetime(v).date()))
    return df


def save_data(df: pd.DataFrame) -> None:
    df.to_csv(DATA_PATH, index=False)


def compute_overdue(row) -> bool:
    if row.get("status") in ("Approved", "Approved as Noted"):
        return False
    due = parse_date(row.get("due_date"))
    if pd.isna(due):
        return False
    return due < date.today()


app = Dash(__name__)
app.title = "Submittals Tracker"

app.layout = html.Div(
    style={"maxWidth": "1200px", "margin": "20px auto", "fontFamily": "Arial"},
    children=[
        html.H2("Submittals Tracking (Dash + Plotly)"),
        dcc.Store(id="store-data"),
        html.Div(
            style={"display": "flex", "gap": "12px", "alignItems": "center"},
            children=[
                html.Button("Reload CSV", id="btn-reload"),
                html.Button("Add Row", id="btn-add"),
                html.Button("Save Changes", id="btn-save"),
                html.Span(id="save-msg", style={"marginLeft": "10px"}),
                html.Div(style={"flex": 1}),
                dcc.Input(
                    id="search",
                    type="text",
                    placeholder="Search (submittal no, title, trade, spec...)",
                    style={"width": "380px"},
                ),
            ],
        ),
        html.Hr(),
        html.Div(
            style={"display": "grid", "gridTemplateColumns": "1fr 1fr", "gap": "14px"},
            children=[
                dcc.Graph(id="fig-status"),
                dcc.Graph(id="fig-ball"),
            ],
        ),
        html.Hr(),
        dash_table.DataTable(
            id="table",
            editable=True,
            row_deletable=True,
            page_size=15,
            sort_action="native",
            filter_action="none",
            style_table={"overflowX": "auto"},
            style_cell={"minWidth": 100, "maxWidth": 260, "whiteSpace": "normal"},
            style_header={"fontWeight": "bold"},
            columns=[
                {"name": "Spec", "id": "spec_section"},
                {"name": "Submittal #", "id": "submittal_no"},
                {"name": "Title", "id": "title"},
                {"name": "Trade", "id": "trade"},
                {"name": "Vendor", "id": "vendor"},
                {"name": "Submitted", "id": "date_submitted"},
                {"name": "Due", "id": "due_date"},
                {"name": "Returned", "id": "returned_date"},
                {
                    "name": "Status",
                    "id": "status",
                    "presentation": "dropdown",
                },
                {
                    "name": "Ball in Court",
                    "id": "ball_in_court",
                    "presentation": "dropdown",
                },
                {"name": "Rev", "id": "revision"},
                {"name": "Notes", "id": "notes"},
                {"name": "File URL", "id": "file_url"},
            ],
            dropdown={
                "status": {"options": [{"label": s, "value": s} for s in STATUSES]},
                "ball_in_court": {
                    "options": [{"label": b, "value": b} for b in BALL_IN_COURT]
                },
            },
            style_data_conditional=[
                # overdue rows: light red background
                {
                    "if": {"filter_query": "{__overdue} = 'True'"},
                    "fontWeight": "bold",
                    "textDecoration": "none",
                },
            ],
        ),
        html.Div(id="hidden", style={"display": "none"}),
        # footer note
        html.Div(
            style={"marginTop": "10px", "fontSize": "12px", "color": "#555"},
            children=[
                "Tip: Use YYYY-MM-DD for dates. Overdue = Due date before today and not Approved.",
            ],
        ),
    ],
)


@app.callback(
    Output("store-data", "data"),
    Input("btn-reload", "n_clicks"),
    prevent_initial_call=False,
)
def init_or_reload(_):
    df = load_data()
    # add computed helper column for conditional styling
    df["__overdue"] = df.apply(lambda r: str(compute_overdue(r)), axis=1)
    return df.to_dict("records")


@app.callback(
    Output("table", "data"),
    Input("store-data", "data"),
    Input("btn-add", "n_clicks"),
    Input("search", "value"),
    State("table", "data"),
    prevent_initial_call=False,
)
def update_table(store_rows, n_add, q, current_rows):
    trigger = dash.callback_context.triggered[0]["prop_id"].split(".")[0]

    # base = store
    rows = store_rows or []

    # add row
    if trigger == "btn-add":
        new_row = {k: "" for k in (rows[0].keys() if rows else load_data().columns)}
        new_row["status"] = "Draft"
        new_row["ball_in_court"] = "GC"
        new_row["revision"] = "0"
        new_row["__overdue"] = "False"
        rows = (current_rows or rows) + [new_row]

    # search filter (client-side-like filtering)
    q = (q or "").strip().lower()
    if q:
        def match(r):
            return any(q in str(v).lower() for v in r.values())
        rows = [r for r in rows if match(r)]

    return rows


@app.callback(
    Output("fig-status", "figure"),
    Output("fig-ball", "figure"),
    Input("store-data", "data"),
)
def update_figs(rows):
    df = pd.DataFrame(rows or [])
    if df.empty:
        return px.bar(title="Status Counts"), px.bar(title="Ball-in-Court Counts")

    # drop helper col for grouping safety
    dfx = df.copy()
    if "__overdue" in dfx.columns:
        pass

    status_counts = dfx["status"].replace("", "Unspecified").value_counts().reset_index()
    status_counts.columns = ["status", "count"]
    fig1 = px.bar(status_counts, x="status", y="count", title="Submittals by Status")

    ball_counts = (
        dfx["ball_in_court"].replace("", "Unspecified").value_counts().reset_index()
    )
    ball_counts.columns = ["ball_in_court", "count"]
    fig2 = px.bar(ball_counts, x="ball_in_court", y="count", title="Ball-in-Court")

    return fig1, fig2


@app.callback(
    Output("save-msg", "children"),
    Output("store-data", "data"),
    Input("btn-save", "n_clicks"),
    State("table", "data"),
    prevent_initial_call=True,
)
def save_changes(n, rows):
    if not rows:
        return "Nothing to save.", no_update

    df = pd.DataFrame(rows)
    # recompute overdue helper
    df["__overdue"] = df.apply(lambda r: str(compute_overdue(r)), axis=1)

    # save without helper column
    df_to_save = df.drop(columns=["__overdue"], errors="ignore")
    save_data(df_to_save)

    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return f"Saved at {ts}", df.to_dict("records")


if __name__ == "__main__":
    app.run(debug=True)