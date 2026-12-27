from pathlib import Path

import streamlit as st

# Sumber warna bersama untuk CSS, SVG dan Plotly.
COLORS = {
    "bg": "#160e09", "ink": "#fff5e7", "muted": "#ddc3a9", "accent": "#ffb461",
    "glass": "rgba(255,232,199,.065)", "edge": "rgba(244,190,127,.21)",
    "glow": "rgba(210,101,28,.18)", "good": "#47e2ad", "moderate": "#ffda44",
    "bad": "#ff647b", "clear": "rgba(0,0,0,0)",
}
LIGHT = {"bg": "#fcf3e6", "ink": "#321e11", "muted": "#70513c", "accent": "#9a4308",
         "edge": "rgba(93,49,18,.24)", "glass": "rgba(255,255,255,.55)"}
CATEGORIES = {"good": "Baik", "moderate": "Sedang", "bad": "Tidak Sehat", "muted": "N/A"}


def category(aqi):
    return {1: "good", 2: "moderate", 3: "bad", 4: "bad", 5: "bad"}.get(aqi, "muted")


def palette():
    return COLORS | LIGHT if st.session_state.get("light") else COLORS


def load_css():
    tokens = "".join(f"--{key}:{value};" for key, value in palette().items())
    css = (Path(__file__).resolve().parents[1] / "assets/style.css").read_text(encoding="utf-8")
    st.markdown(f"<style>:root{{{tokens}}}{css}</style>", unsafe_allow_html=True)


def chart(fig, height=320):
    colors = palette()
    fig.update_layout(height=height, paper_bgcolor=colors["clear"], plot_bgcolor=colors["clear"],
                      font_color=colors["ink"],
                      margin=dict(t=16, l=12, r=12, b=10) | fig.layout.margin.to_plotly_json(),
                      legend=dict(orientation="h", y=-0.25) | fig.layout.legend.to_plotly_json(),
                      xaxis_gridcolor=colors["edge"], yaxis_gridcolor=colors["edge"])
    st.plotly_chart(fig, use_container_width=True, theme=None, config={"displayModeBar": False})


def time_series_chart(fig):
    # Legenda di atas agar tidak bertumpuk dengan tanggal dan judul sumbu waktu.
    fig.update_layout(margin=dict(l=72, r=36, t=56, b=84),
                      legend=dict(y=1.06, yanchor="bottom", x=1, xanchor="right"))
    fig.update_xaxes(title="WIB", automargin=True, title_standoff=16)
    fig.update_yaxes(title="µg/m³", automargin=True, title_standoff=16)
    chart(fig, 380)
