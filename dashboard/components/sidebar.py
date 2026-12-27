"""Kontrol utama tetap terlihat saat sidebar Streamlit ditutup."""
import streamlit as st


def controls(cities):
    public, technical = "Publik / Health Advisory", "Analis / Teknis"
    mode, city_box, period, theme = st.columns([4, 2, 1.5, 1])
    analyst = mode.radio("Mode", [public, technical], horizontal=True) == technical
    city = city_box.selectbox("Kota", cities, index=cities.index("Jakarta") if "Jakarta" in cities else 0)
    days = period.selectbox("Riwayat", [7, 14, 30], format_func=lambda n: f"{n} hari")
    theme.toggle("Terang", key="light")
    return analyst, city, days
