"""Cirsmas skice: robeža (KML/KMZ/SHP/GeoJSON vai Kartes laukums) -> A4 PDF ar koordinātu tabulu.

Moduļi:
  koordinatas — LKS-92 / LKS-2020 TM pārrēķini (pyproj + LĢIA NTv2 virsma dati/lks/)
  ievade      — failu nolasīšana, koordinātu sistēmas noteikšana, atribūtu atpazīšana
  geometrija  — tīrīšana, vienkāršošana, numerācija, platība
  lapa        — lapas izkārtojums un zīmējums (zīmēšanas operāciju saraksts)
  pdf / svg   — operāciju renderēšana uz PDF (fpdf2) un priekšskatījumam (SVG)
  eksports    — SHP (ZIP) un CSV
  fons        — fona karte no LVM GEO WMS

Sadaļa ir neatkarīga no pārējām: Karti tikai nolasa (cirsmu robežas), neko tajā nemaina.
"""
