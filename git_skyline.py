#!/usr/bin/env python3
"""
git-skyline: A 3D GitHub Skyline for your local git repos.
Usage: python3 git_skyline.py [repo_path] [--year YEAR] [--port PORT]
"""

import subprocess
import json
import sys
import os
import argparse
import http.server
import socketserver
import webbrowser
import threading
from collections import defaultdict
from datetime import datetime, date, timedelta
import tempfile
import shutil


# ─────────────────────────────────────────────────────────────────────────────
# Git parsing
# ─────────────────────────────────────────────────────────────────────────────

def _build_year_grid(commits_by_date, all_authors, year):
    """Build the 53-week grid for a single year from the full commit map."""
    year_start = date(year, 1, 1)
    year_end   = date(year, 12, 31)

    sunday_offset = (year_start.weekday() + 1) % 7
    current = year_start - timedelta(days=sunday_offset)

    weeks = []
    while current <= year_end or len(weeks) < 53:
        week = []
        for d in range(7):
            day = current + timedelta(days=d)
            day_str = day.strftime('%Y-%m-%d')
            week.append({
                'date':      day_str,
                'in_year':   day.year == year,
                'total':     sum(commits_by_date.get(day_str, {}).values()),
                'by_author': dict(commits_by_date.get(day_str, {})),
            })
        weeks.append(week)
        current += timedelta(days=7)
        if current > year_end + timedelta(days=7):
            break

    weeks = weeks[:53]

    max_total = max(
        (day['total'] for week in weeks for day in week if day['in_year']),
        default=1,
    ) or 1

    max_by_author = {}
    for author in all_authors:
        max_by_author[author] = max(
            (day['by_author'].get(author, 0)
             for week in weeks for day in week if day['in_year']),
            default=1,
        ) or 1

    year_commits = sum(
        v
        for day_str, authors in commits_by_date.items()
        if day_str.startswith(str(year))
        for v in authors.values()
    )

    # Compute which week index each month first appears in (for labels)
    month_labels = []
    seen_months = set()
    for wi, week in enumerate(weeks):
        for day in week:
            if not day['in_year']:
                continue
            month = int(day['date'][5:7])
            if month not in seen_months:
                seen_months.add(month)
                month_labels.append({
                    'week_index': wi,
                    'month': month,
                    'label': ['Jan','Feb','Mar','Apr','May','Jun',
                              'Jul','Aug','Sep','Oct','Nov','Dec'][month - 1],
                })
            break  # only need first day of each week

    return {
        'year':          year,
        'authors':       all_authors,
        'weeks':         weeks,
        'max_total':     max_total,
        'max_by_author': max_by_author,
        'total_commits': year_commits,
        'month_labels':  month_labels,
    }


def parse_git_log(repo_path, default_year=None):
    """Parse the full git history and return data for every year."""
    try:
        result = subprocess.run(
            ['git', 'rev-parse', '--show-toplevel'],
            cwd=repo_path, capture_output=True, text=True,
        )
        if result.returncode != 0:
            print(f"Error: {repo_path} is not a git repository.")
            sys.exit(1)

        repo_root = result.stdout.strip()
        repo_name = os.path.basename(repo_root)

        cmd = ['git', 'log', '--format=%H|%ae|%an|%ad',
               '--date=format:%Y-%m-%d', '--all']
        result = subprocess.run(cmd, cwd=repo_root, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"Error running git log: {result.stderr}")
            sys.exit(1)

        commits_by_date = defaultdict(lambda: defaultdict(int))
        authors = set()
        all_dates = set()

        for line in result.stdout.strip().split('\n'):
            if not line:
                continue
            parts = line.split('|')
            if len(parts) < 4:
                continue
            _, email, author_name, commit_date = parts[0], parts[1], parts[2], parts[3]
            author_key = author_name.strip() or email.strip()
            commits_by_date[commit_date][author_key] += 1
            authors.add(author_key)
            all_dates.add(commit_date)

        if not all_dates:
            print("No commits found.")
            sys.exit(1)

        available_years = sorted(set(int(d[:4]) for d in all_dates))
        all_authors = sorted(list(authors))

        if default_year and default_year not in available_years:
            print(f"Warning: no commits for {default_year}; using most recent year.")
            default_year = available_years[-1]
        elif not default_year:
            default_year = available_years[-1]

        all_years_data = {}
        for y in available_years:
            all_years_data[str(y)] = _build_year_grid(commits_by_date, all_authors, y)

        return {
            'repo_name':       repo_name,
            'repo_path':       str(repo_root),
            'default_year':    default_year,
            'available_years': available_years,
            'authors':         all_authors,
            'all_years':       all_years_data,
        }

    except FileNotFoundError:
        print("Error: git is not installed or not in PATH.")
        sys.exit(1)


# ─────────────────────────────────────────────────────────────────────────────
# HTML generation
# ─────────────────────────────────────────────────────────────────────────────

def build_html(data):
    """Build the standalone HTML with all years embedded for client-side switching."""
    all_years_json  = json.dumps(data['all_years'])
    available_years = data['available_years']
    default_year    = data['default_year']
    repo_name       = data['repo_name']
    all_authors     = data['authors']

    year_options = ''.join(
        f'<option value="{y}" {"selected" if y == default_year else ""}>{y}</option>'
        for y in available_years
    )
    author_options = ''.join(
        f'<option value="{a}">{a}</option>'
        for a in all_authors
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{repo_name} · Git Skyline</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@300;400;600;700&display=swap');

  *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}

  :root {{
    --bg:      #0d1117;
    --surface: #161b22;
    --border:  #21262d;
    --text:    #e6edf3;
    --muted:   #7d8590;
    --accent:  #00ffd2;
    --glow:    rgba(0,255,210,0.18);
  }}

  html, body {{ height:100%; background:var(--bg); color:var(--text);
    font-family:'JetBrains Mono','Fira Code',monospace; overflow:hidden; }}

  #canvas-container {{ position:fixed; inset:0; z-index:0; }}

  /* ── Top bar ── */
  #topbar {{
    position:fixed; top:0; left:0; right:0; z-index:10;
    display:flex; align-items:center; gap:16px; padding:12px 24px;
    background:linear-gradient(180deg,rgba(13,17,23,0.98) 70%,transparent);
    border-bottom:1px solid var(--border); flex-wrap:wrap;
  }}
  #repo-title {{
    font-size:18px; font-weight:700; color:var(--accent);
    text-shadow:0 0 20px var(--glow); letter-spacing:-0.5px; flex-shrink:0;
  }}
  #repo-title span {{ color:var(--muted); font-weight:300; }}
  .ctrl-group {{ display:flex; align-items:center; gap:8px; margin-left:auto; flex-wrap:wrap; }}
  label {{ font-size:11px; color:var(--muted); letter-spacing:0.5px; text-transform:uppercase; }}
  select, button {{
    background:var(--surface); border:1px solid var(--border);
    color:var(--text); font-family:inherit; font-size:12px;
    padding:5px 10px; border-radius:4px; cursor:pointer;
    transition:border-color .15s,box-shadow .15s; outline:none;
  }}
  select:hover,select:focus,button:hover,button:focus {{
    border-color:var(--accent); box-shadow:0 0 0 2px rgba(0,255,210,.12);
  }}
  button.active {{ border-color:var(--accent); color:var(--accent); box-shadow:0 0 0 1px var(--accent),0 0 12px var(--glow); }}

  /* ── Stats bar ── */
  #statsbar {{
    position:fixed; bottom:0; left:0; right:0; z-index:10;
    display:flex; align-items:center; gap:28px; padding:10px 24px;
    background:linear-gradient(0deg,rgba(13,17,23,0.98) 70%,transparent);
    border-top:1px solid var(--border); flex-wrap:wrap;
  }}
  .stat {{ display:flex; flex-direction:column; gap:2px; }}
  .stat-val {{ font-size:20px; font-weight:700; color:var(--accent); text-shadow:0 0 12px var(--glow); line-height:1; }}
  .stat-label {{ font-size:10px; color:var(--muted); letter-spacing:.8px; text-transform:uppercase; }}

  /* ── Tooltip ── */
  #tooltip {{
    position:fixed; z-index:20; background:var(--surface);
    border:1px solid var(--accent); border-radius:6px;
    padding:10px 14px; font-size:12px; color:var(--text);
    box-shadow:0 0 20px rgba(0,255,210,.15),0 4px 20px rgba(0,0,0,.6);
    pointer-events:none; display:none; max-width:220px; line-height:1.6;
  }}
  #tooltip .tt-date {{ font-weight:700; color:var(--accent); margin-bottom:6px; }}
  #tooltip .tt-row {{ display:flex; justify-content:space-between; gap:12px; }}
  #tooltip .tt-author {{ color:var(--muted); }}
  #tooltip .tt-count {{ font-weight:600; color:var(--text); }}

  /* ── Legend ── */
  #legend {{
    position:fixed; right:24px; top:50%; transform:translateY(-50%);
    z-index:10; display:flex; flex-direction:column; gap:6px;
    background:rgba(22,27,34,.85); border:1px solid var(--border);
    border-radius:8px; padding:12px 14px; font-size:11px; max-width:160px;
  }}
  #legend h4 {{ font-size:10px; text-transform:uppercase; letter-spacing:.8px; color:var(--muted); margin-bottom:4px; }}
  .legend-item {{ display:flex; align-items:center; gap:8px; cursor:pointer; padding:2px 4px; border-radius:3px; transition:background .1s; }}
  .legend-item:hover {{ background:var(--border); }}
  .legend-dot {{ width:10px; height:10px; border-radius:2px; flex-shrink:0; }}
  .legend-name {{ white-space:nowrap; overflow:hidden; text-overflow:ellipsis; color:var(--text); }}

  #hint {{ position:fixed; left:24px; bottom:60px; z-index:10; font-size:10px; color:var(--muted); line-height:1.8; letter-spacing:.3px; }}
</style>
</head>
<body>

<div id="canvas-container"></div>

<div id="topbar">
  <div id="repo-title"><span>~/</span>{repo_name} <span>·</span> skyline</div>
  <div class="ctrl-group">
    <label>Year</label>
    <select id="year-select">{year_options}</select>
    <label>View</label>
    <button id="btn-all" class="active" onclick="setAuthor(null)">All</button>
    <select id="author-select">
      <option value="">— by author —</option>
      {author_options}
    </select>
    <button id="btn-rotate" onclick="toggleRotate()" title="Auto-rotate">&#9654; Rotate</button>
  </div>
</div>

<div id="tooltip"></div>

<div id="statsbar">
  <div class="stat"><div class="stat-val" id="stat-commits">0</div><div class="stat-label">Commits</div></div>
  <div class="stat"><div class="stat-val" id="stat-days">0</div><div class="stat-label">Active Days</div></div>
  <div class="stat"><div class="stat-val" id="stat-streak">0</div><div class="stat-label">Max Streak</div></div>
  <div class="stat"><div class="stat-val" id="stat-peak">0</div><div class="stat-label">Peak Day</div></div>
  <div class="stat" style="margin-left:auto">
    <div class="stat-val" id="stat-author" style="font-size:13px;color:var(--muted)">all authors</div>
    <div class="stat-label">Showing</div>
  </div>
</div>

<div id="legend"><h4>Authors</h4></div>
<div id="hint">Drag to rotate<br>Scroll to zoom<br>Hover a bar for details<br>&#9654; for auto-rotate</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
<script>

// ── All years data (embedded at build time) ───────────────────────────────────
const ALL_YEARS = {all_years_json};
const AVAILABLE_YEARS = {json.dumps(available_years)};
const ALL_AUTHORS     = {json.dumps(all_authors)};

let currentYear   = {default_year};
let currentAuthor = null;
let REPO_DATA     = ALL_YEARS[String(currentYear)];

// ── Colour palette ────────────────────────────────────────────────────────────
const AUTHOR_COLORS = [
  0x00ffd2,0x7c3aed,0xff6b6b,0xfbbf24,0x34d399,
  0x60a5fa,0xf472b6,0xfb923c,0xa78bfa,0x2dd4bf,
];
function authorColor(idx) {{ return AUTHOR_COLORS[idx % AUTHOR_COLORS.length]; }}

// ── Three.js setup ────────────────────────────────────────────────────────────
const container = document.getElementById('canvas-container');
const W = () => window.innerWidth;
const H = () => window.innerHeight;

const renderer = new THREE.WebGLRenderer({{ antialias:true, alpha:true }});
renderer.setPixelRatio(window.devicePixelRatio);
renderer.setSize(W(), H());
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.2;
container.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x0d1117);
scene.fog = new THREE.FogExp2(0x0d1117, 0.018);

const camera = new THREE.PerspectiveCamera(45, W()/H(), 0.1, 500);

// ── Orbit controls ────────────────────────────────────────────────────────────
let isDragging=false,lastX=0,lastY=0;
let autoRotate=false;
const ROTATE_SPEED=0.004;
let theta=0.3,phi=0.5,radius=72;
let targetTheta=theta,targetPhi=phi,targetRadius=radius;

function updateCamera() {{
  camera.position.x = radius*Math.sin(phi)*Math.sin(theta);
  camera.position.y = radius*Math.cos(phi);
  camera.position.z = radius*Math.sin(phi)*Math.cos(theta);
  camera.lookAt(0,4,0);
}}
updateCamera();

renderer.domElement.addEventListener('mousedown',e=>{{isDragging=true;lastX=e.clientX;lastY=e.clientY;}});
window.addEventListener('mouseup',()=>isDragging=false);
window.addEventListener('mousemove',e=>{{
  if(!isDragging)return;
  targetTheta+=(e.clientX-lastX)*0.008;
  targetPhi=Math.max(0.15,Math.min(Math.PI/2.2,targetPhi+(e.clientY-lastY)*0.006));
  lastX=e.clientX;lastY=e.clientY;
}});
renderer.domElement.addEventListener('wheel',e=>{{
  targetRadius=Math.max(25,Math.min(150,targetRadius+e.deltaY*0.08));
}});

// ── Lighting ──────────────────────────────────────────────────────────────────
scene.add(new THREE.AmbientLight(0x1a2540,2.5));
const sun=new THREE.DirectionalLight(0xffffff,1.8);
sun.position.set(30,60,30);sun.castShadow=true;
sun.shadow.mapSize.set(2048,2048);
sun.shadow.camera.left=-60;sun.shadow.camera.right=60;
sun.shadow.camera.top=60;sun.shadow.camera.bottom=-60;
scene.add(sun);
const fill=new THREE.DirectionalLight(0x7c3aed,0.6);fill.position.set(-20,20,-20);scene.add(fill);
const rim=new THREE.DirectionalLight(0x00ffd2,0.4);rim.position.set(0,10,-40);scene.add(rim);

// ── State ─────────────────────────────────────────────────────────────────────
let barMeshes=[],barData=[],platformMesh=null,monthSprites=[];

// ── Layout constants ──────────────────────────────────────────────────────────
const BAR_W=1.0,BAR_GAP=0.18,CELL=BAR_W+BAR_GAP;
const MIN_H=0.08,MAX_H=18;

function gridDims() {{
  const wc=REPO_DATA.weeks.length,dc=7;
  const tw=wc*CELL,td=dc*CELL;
  return {{wc,dc,tw,td,ox:-tw/2+CELL/2,oz:-td/2+CELL/2}};
}}

function getBarHeight(dayObj,author) {{
  const val=author?(dayObj.by_author[author]||0):dayObj.total;
  const maxVal=author?(REPO_DATA.max_by_author[author]||1):REPO_DATA.max_total;
  if(val===0)return MIN_H;
  return MIN_H+(val/maxVal)*(MAX_H-MIN_H);
}}

// ── Build scene ───────────────────────────────────────────────────────────────
// ── Canvas-texture helper for month labels ────────────────────────────────────
function makeMonthSprite(text) {{
  const canvas = document.createElement('canvas');
  canvas.width = 128; canvas.height = 48;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, 128, 48);
  ctx.font = 'bold 28px "JetBrains Mono", monospace';
  ctx.fillStyle = '#7d8590';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, 64, 24);
  const tex = new THREE.CanvasTexture(canvas);
  const mat = new THREE.SpriteMaterial({{ map: tex, transparent: true, depthWrite: false }});
  const sprite = new THREE.Sprite(mat);
  sprite.scale.set(3.2, 1.2, 1);
  return sprite;
}}

function buildScene(author) {{
  barMeshes.forEach(m=>scene.remove(m));
  monthSprites.forEach(s=>scene.remove(s));
  barMeshes=[];barData=[];monthSprites=[];
  if(platformMesh)scene.remove(platformMesh);

  const {{wc,dc,tw,td,ox,oz}}=gridDims();

  const platGeo=new THREE.BoxGeometry(tw+2,0.4,td+2);
  const platMat=new THREE.MeshStandardMaterial({{color:0x161b22,roughness:0.8,metalness:0.1}});
  platformMesh=new THREE.Mesh(platGeo,platMat);
  platformMesh.position.y=-0.2;platformMesh.receiveShadow=true;
  scene.add(platformMesh);

  // Month labels along the front edge of the platform
  const frontZ = oz + 7*CELL + 1.8;
  (REPO_DATA.month_labels || []).forEach(ml => {{
    const sprite = makeMonthSprite(ml.label);
    sprite.position.set(ox + ml.week_index * CELL, 0.22, frontZ);
    scene.add(sprite);
    monthSprites.push(sprite);
  }});

  REPO_DATA.weeks.forEach((week,wi)=>{{
    week.forEach((day,di)=>{{
      if(!day.in_year)return;
      const h=getBarHeight(day,author);
      const x=ox+wi*CELL,z=oz+di*CELL;

      let color;
      if(author){{
        color=authorColor(ALL_AUTHORS.indexOf(author));
      }}else{{
        const sorted=Object.entries(day.by_author).sort((a,b)=>b[1]-a[1]);
        color=sorted.length>0?authorColor(ALL_AUTHORS.indexOf(sorted[0][0])):0x21262d;
      }}

      const val=author?(day.by_author[author]||0):day.total;
      const geo=new THREE.BoxGeometry(BAR_W,h,BAR_W);
      geo.translate(0,h/2,0);
      const intensity=val===0?0:0.4+0.6*(h/MAX_H);
      const mat=new THREE.MeshStandardMaterial({{
        color:val===0?0x21262d:color,
        emissive:val===0?0x000000:color,
        emissiveIntensity:val===0?0:intensity*0.35,
        roughness:0.3,metalness:0.5,
      }});
      const mesh=new THREE.Mesh(geo,mat);
      mesh.position.set(x,0,z);mesh.castShadow=true;mesh.receiveShadow=true;
      scene.add(mesh);barMeshes.push(mesh);barData.push({{day,mesh}});
    }});
  }});

  updateStats(author);
  buildLegend(author);
}}

// ── Stats ─────────────────────────────────────────────────────────────────────
function updateStats(author) {{
  let total=0,active=0,peak=0,maxStreak=0,cur=0;
  REPO_DATA.weeks.flatMap(w=>w.filter(d=>d.in_year)).forEach(day=>{{
    const val=author?(day.by_author[author]||0):day.total;
    total+=val;
    if(val>0){{active++;cur++;if(cur>maxStreak)maxStreak=cur;}}else{{cur=0;}}
    if(val>peak)peak=val;
  }});
  document.getElementById('stat-commits').textContent=total.toLocaleString();
  document.getElementById('stat-days').textContent=active.toLocaleString();
  document.getElementById('stat-streak').textContent=maxStreak;
  document.getElementById('stat-peak').textContent=peak.toLocaleString();
  document.getElementById('stat-author').textContent=author||'all authors';
}}

// ── Legend ────────────────────────────────────────────────────────────────────
function buildLegend(activeAuthor) {{
  const legend=document.getElementById('legend');
  legend.innerHTML='<h4>Authors</h4>';
  ALL_AUTHORS.forEach((a,i)=>{{
    const color='#'+authorColor(i).toString(16).padStart(6,'0');
    const item=document.createElement('div');
    item.className='legend-item';
    item.style.opacity=(activeAuthor&&activeAuthor!==a)?'0.35':'1';
    item.innerHTML=`<div class="legend-dot" style="background:${{color}}"></div><div class="legend-name" title="${{a}}">${{a}}</div>`;
    item.onclick=()=>setAuthor(a===activeAuthor?null:a);
    legend.appendChild(item);
  }});
}}

// ── Controls ──────────────────────────────────────────────────────────────────
function setAuthor(author) {{
  currentAuthor=author;
  document.getElementById('btn-all').classList.toggle('active',author===null);
  document.getElementById('author-select').value=author||'';
  buildScene(author);
}}

function setYear(year) {{
  currentYear=year;
  REPO_DATA=ALL_YEARS[String(year)];
  // Reset author if they have no commits in this year
  if(currentAuthor&&!(currentAuthor in REPO_DATA.max_by_author)){{
    currentAuthor=null;
    document.getElementById('btn-all').classList.add('active');
    document.getElementById('author-select').value='';
  }}
  buildScene(currentAuthor);
}}

document.getElementById('year-select').addEventListener('change',e=>{{
  setYear(parseInt(e.target.value,10));
}});

document.getElementById('author-select').addEventListener('change',e=>{{
  setAuthor(e.target.value||null);
}});

// ── Raycasting / hover ────────────────────────────────────────────────────────
const raycaster=new THREE.Raycaster();
const mouse=new THREE.Vector2();
const tooltip=document.getElementById('tooltip');
let hoveredMesh=null;

window.addEventListener('mousemove',e=>{{
  mouse.x=(e.clientX/W())*2-1;
  mouse.y=-(e.clientY/H())*2+1;
  raycaster.setFromCamera(mouse,camera);
  const hits=raycaster.intersectObjects(barMeshes);
  if(hits.length>0){{
    const idx=barMeshes.indexOf(hits[0].object);
    if(idx>=0){{
      const {{day}}=barData[idx];
      hoveredMesh=hits[0].object;
      let html=`<div class="tt-date">${{day.date}}</div>`;
      const sorted=Object.entries(day.by_author).sort((a,b)=>b[1]-a[1]);
      if(sorted.length===0){{
        html+=`<div style="color:var(--muted);font-size:11px">No commits</div>`;
      }}else{{
        sorted.forEach(([a,cnt])=>{{
          const ci=ALL_AUTHORS.indexOf(a);
          const col='#'+authorColor(ci).toString(16).padStart(6,'0');
          html+=`<div class="tt-row"><span class="tt-author" style="color:${{col}}">${{a}}</span><span class="tt-count">${{cnt}}</span></div>`;
        }});
        if(sorted.length>1)html+=`<div class="tt-row" style="margin-top:4px;border-top:1px solid var(--border);padding-top:4px"><span class="tt-author">Total</span><span class="tt-count">${{day.total}}</span></div>`;
      }}
      tooltip.innerHTML=html;
      tooltip.style.display='block';
      tooltip.style.left=(e.clientX+16)+'px';
      tooltip.style.top=(e.clientY-10)+'px';
      const rect=tooltip.getBoundingClientRect();
      if(rect.right>W()-10)tooltip.style.left=(e.clientX-rect.width-16)+'px';
      if(rect.bottom>H()-50)tooltip.style.top=(e.clientY-rect.height)+'px';
    }}
  }}else{{
    hoveredMesh=null;
    tooltip.style.display='none';
  }}
}});

// ── Starfield ─────────────────────────────────────────────────────────────────
(function(){{
  const geo=new THREE.BufferGeometry(),pos=[];
  for(let i=0;i<1200;i++)pos.push((Math.random()-.5)*400,(Math.random()-.5)*200+60,(Math.random()-.5)*400);
  geo.setAttribute('position',new THREE.Float32BufferAttribute(pos,3));
  scene.add(new THREE.Points(geo,new THREE.PointsMaterial({{color:0x7d8590,size:0.25,transparent:true,opacity:0.6}})));
}})();

// ── Auto-rotate ──────────────────────────────────────────────────────────────
function toggleRotate() {{
  autoRotate=!autoRotate;
  const btn=document.getElementById('btn-rotate');
  btn.classList.toggle('active',autoRotate);
  btn.innerHTML=autoRotate?'&#9646;&#9646; Rotate':'&#9654; Rotate';
}}

// ── Animate ───────────────────────────────────────────────────────────────────
const clock=new THREE.Clock();
function animate(){{
  requestAnimationFrame(animate);
  const t=clock.getElapsedTime();
  if(autoRotate&&!isDragging) targetTheta+=ROTATE_SPEED;
  theta+=(targetTheta-theta)*0.08;
  phi+=(targetPhi-phi)*0.08;
  radius+=(targetRadius-radius)*0.08;
  updateCamera();
  if(hoveredMesh)hoveredMesh.material.emissiveIntensity=0.5+0.3*Math.sin(t*6);
  renderer.render(scene,camera);
}}

buildScene(null);
animate();
window.addEventListener('resize',()=>{{camera.aspect=W()/H();camera.updateProjectionMatrix();renderer.setSize(W(),H());}});
</script>
</body>
</html>"""


# ─────────────────────────────────────────────────────────────────────────────
# Serve / CLI
# ─────────────────────────────────────────────────────────────────────────────

def serve(repo_path, default_year, port):
    print(f"\n🔍 Parsing git history in: {repo_path}")
    data = parse_git_log(repo_path, default_year)
    years = data['available_years']
    print(f"✅ Found {len(data['authors'])} author(s) across {len(years)} year(s): {', '.join(map(str, years))}")
    print(f"📅 Default year: {data['default_year']}")

    html = build_html(data)

    tmpdir = tempfile.mkdtemp(prefix='git-skyline-')
    html_path = os.path.join(tmpdir, 'index.html')
    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(html)

    os.chdir(tmpdir)

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args): pass

    with socketserver.TCPServer(("", port), Handler) as httpd:
        url = f"http://localhost:{port}"
        print(f"\n🚀 Serving at {url}")
        print(f"   Press Ctrl+C to stop\n")
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n👋 Stopped.")
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(
        description='Generate a 3D Git Skyline from a local repository.',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 git_skyline.py .                    # Current directory
  python3 git_skyline.py ~/projects/myapp     # Specific repo
  python3 git_skyline.py . --year 2023        # Open on a specific year
  python3 git_skyline.py . --port 9000        # Custom port
  python3 git_skyline.py . --output out.html  # Save standalone file
        """
    )
    parser.add_argument('repo', nargs='?', default='.', help='Path to git repository')
    parser.add_argument('--year', type=int, default=None, help='Year to show by default')
    parser.add_argument('--port', type=int, default=8765, help='Local server port (default: 8765)')
    parser.add_argument('--output', type=str, default=None, help='Save HTML to file')
    args = parser.parse_args()

    repo_path = os.path.abspath(args.repo)
    if not os.path.isdir(repo_path):
        print(f"Error: '{repo_path}' is not a directory.")
        sys.exit(1)

    if args.output:
        data = parse_git_log(repo_path, args.year)
        html = build_html(data)
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(html)
        print(f"✅ Saved to {args.output}")
        print(f"   Open in your browser: file://{os.path.abspath(args.output)}")
    else:
        serve(repo_path, args.year, args.port)


if __name__ == '__main__':
    main()
