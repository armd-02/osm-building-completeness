#!/usr/bin/env python3
"""Build the site favicon: blue rounded square with a white
two-block skyline; windows punched out in the base blue.
Outputs favicon.svg, PNGs (16/32/48/180) and favicon.ico."""
import subprocess

BLUE = "#2b6cb0"
cols_tall = [19.7, 26.9]
rows_tall = [17.8, 25.0, 32.2, 39.4, 46.6]
col_short = 39.3
rows_short = [32.2, 39.4, 46.6]

wins = []
for x in cols_tall:
    for y in rows_tall:
        wins.append(f'    <rect x="{x}" y="{y}" width="3.4" height="3.4" rx="0.7"/>')
for y in rows_short:
    wins.append(f'    <rect x="{col_short}" y="{y}" width="3.4" height="3.4" rx="0.7"/>')

svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="14" fill="{BLUE}"/>
  <path d="M16 54V14h18v12h14v28z" fill="#ffffff"/>
  <g fill="{BLUE}">
{chr(10).join(wins)}
  </g>
</svg>
'''
open("favicon.svg", "w").write(svg)
print("favicon.svg written")

for size, name in ((180, "apple-touch-icon.png"), (48, "icon-48.png"),
                   (32, "icon-32.png"), (16, "icon-16.png")):
    subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size),
                    "favicon.svg", "-o", name], check=True)
    print(name, "ok")

from PIL import Image
imgs = [Image.open(f"icon-{s}.png") for s in (16, 32, 48)]
imgs[0].save("favicon.ico", format="ICO",
             sizes=[(16, 16), (32, 32), (48, 48)],
             append_images=imgs[1:])
print("favicon.ico ok")
