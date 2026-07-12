#!/usr/bin/env python3
"""Generate the Prime Playground interactive 3D prime-number viewer.

The generated HTML uses locally vendored Three.js modules and keeps all
path-generation logic in the browser so controls can recompute the visualization
after clicking Calculate.
"""

from __future__ import annotations

import html
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import secrets
import sys
from pathlib import Path
from string import Template
import tempfile
from urllib.parse import quote, unquote, urlsplit
import webbrowser


DEFAULT_LIMIT = 100000
DEFAULT_MAX_MEMORY_GB = 5.0
ESTIMATED_BROWSER_BYTES_PER_MARKER = 960
DEFAULT_GENERATED_AT = "reproducible build"
STORAGE_ROUTE = "/__prime_playground_storage__"
SETTINGS_STORAGE_KEY = "prime3d.currentSettings.v1"
PRESETS_STORAGE_KEY = "prime3d.presets.v1"
ALLOWED_STORAGE_KEYS = frozenset((SETTINGS_STORAGE_KEY, PRESETS_STORAGE_KEY))
STORAGE_SETTING_IDS = frozenset((
    "speed", "zoom", "limitNumber", "memoryLimitGb", "unlimitedMemory",
    "rule", "useAxisTurnDegrees", "turnDegree", "turnDegreeX", "turnDegreeY", "turnDegreeZ",
    "realtimePathRules",
    "equation", "customAxisEquation", "customAngleEquation", "stepMode", "zMode", "forceFlatten",
    "mapToSphere", "sphereRadius", "sphereRadiusNumber", "sphereStartAxis", "showBoundingSphere",
    "solidBoundingSphere", "sphereColor",
    "colorMode", "markerColorMode", "lineWidth",
    "markerSize", "showXY", "showXZ", "showYZ", "showLines", "showMarkers",
    "gridSquareSize", "gridCenterMode",
    "showMarkerHover", "showEndpoints", "endpointShape", "endpointSize", "endpointStartColor",
    "endpointEndColor", "wrapCube", "tintCubeSides",
    "perfPointMarkers", "perfFastOrbit", "perfLeanRenderer",
    "screenshotResolution", "screenshotInfoPlacement", "screenshotIncludeStats",
    "screenshotIncludeRule", "screenshotIncludeSphere",
))
LEGACY_STORAGE_SETTING_IDS = frozenset(("autoSaveSettings",))
MAX_STORAGE_REQUEST_BYTES = 1024 * 1024
MAX_STORAGE_FILE_BYTES = 1024 * 1024
MAX_STORAGE_STRING_BYTES = 10000
MAX_PRESET_COUNT = 100
MAX_PRESET_NAME_LENGTH = 48


class StorageValidationError(ValueError):
    """Raised when portable storage input is not safe to persist."""


HTML_TEMPLATE = Template(
    r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Prime Playground</title>
  <link rel="icon" href="data:,">
  <style>
    :root {
      color-scheme: dark;
      --bg: #101114;
      --panel: #191b20;
      --panel-2: #22252b;
      --line: #373b44;
      --text: #f1f3f6;
      --muted: #aeb6c2;
      --accent: #66d9a6;
      --accent-2: #7db5ff;
      --warn: #ffd166;
    }

    * {
      box-sizing: border-box;
    }

    body {
      margin: 0;
      overflow: hidden;
      background: var(--bg);
      color: var(--text);
      font: 14px/1.35 system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }

    #app {
      display: grid;
      grid-template-columns: minmax(280px, 340px) minmax(0, 1fr);
      height: 100vh;
      min-height: 0;
    }

    aside {
      min-width: 0;
      overflow: auto;
      padding: 16px;
      background: var(--panel);
      border-right: 1px solid var(--line);
    }

    main {
      position: relative;
      min-width: 0;
      min-height: 0;
    }

    canvas {
      display: block;
      width: 100%;
      height: 100%;
    }

    h1 {
      margin: 0 0 4px;
      font-size: 20px;
      line-height: 1.1;
      letter-spacing: 0;
    }

    .meta {
      margin-bottom: 16px;
      color: var(--muted);
      font-size: 12px;
    }

    fieldset {
      margin: 0 0 14px;
      padding: 12px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: var(--panel-2);
    }

    legend {
      padding: 0 6px;
      color: var(--muted);
      font-size: 12px;
      text-transform: uppercase;
      letter-spacing: .08em;
    }

    label,
    .field {
      display: grid;
      gap: 6px;
      margin-bottom: 12px;
      color: var(--muted);
      font-size: 12px;
    }

    label:last-child,
    .field:last-child {
      margin-bottom: 0;
    }

    .label-title {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }

    .label-title label {
      display: inline;
      margin: 0;
      color: inherit;
      font-size: inherit;
    }

    select,
    input[type="number"],
    input[type="text"],
    input[type="color"],
    textarea,
    input[type="range"] {
      width: 100%;
    }

    select,
    input[type="number"],
    input[type="text"],
    input[type="color"],
    textarea {
      min-height: 34px;
      padding: 6px 8px;
      border: 1px solid #4a505c;
      border-radius: 6px;
      background: #111318;
      color: var(--text);
    }

    textarea {
      min-height: 112px;
      resize: vertical;
      font-family: Consolas, "Liberation Mono", monospace;
      font-size: 12px;
      line-height: 1.4;
    }

    #customAngleEquation {
      min-height: 64px;
    }

    input[type="color"] {
      padding: 3px;
    }

    input[type="range"] {
      accent-color: var(--accent);
    }

    .row {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 128px;
      align-items: center;
      gap: 10px;
    }

    .row input,
    .row select {
      grid-column: 1 / -1;
    }

    .checks {
      display: grid;
      gap: 9px;
    }

    .memory-readout {
      display: grid;
      gap: 3px;
      margin: -4px 0 10px;
      color: var(--muted);
      font-size: 12px;
      font-variant-numeric: tabular-nums;
    }

    .field-note {
      display: block;
      margin-top: 5px;
      color: var(--muted);
      font-size: 12px;
      line-height: 1.35;
    }

    .check {
      display: flex;
      align-items: center;
      gap: 8px;
      margin: 0;
      color: var(--text);
      font-size: 13px;
    }

    button {
      min-height: 36px;
      padding: 8px 10px;
      border: 1px solid #4a505c;
      border-radius: 6px;
      background: #111318;
      color: var(--text);
      cursor: pointer;
    }

    .help-trigger {
      display: inline-grid;
      place-items: center;
      width: 22px;
      min-width: 22px;
      height: 22px;
      min-height: 22px;
      padding: 0;
      border-radius: 50%;
      color: var(--accent-2);
      font-size: 12px;
      font-weight: 700;
    }

    button.primary {
      border-color: #4da77d;
      background: #173528;
      color: #dffbec;
    }

    button:hover,
    select:hover,
    input[type="number"]:hover {
      border-color: #687180;
    }

    .button-row {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
    }

    .button-row.single {
      grid-template-columns: 1fr;
    }

    .button-row.three {
      grid-template-columns: 1fr 1fr 1fr;
    }

    .settings-grid {
      display: grid;
      gap: 8px;
    }

    .calculate-strip {
      position: sticky;
      top: 0;
      z-index: 5;
      margin-bottom: 14px;
      padding: 12px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: var(--panel-2);
      box-shadow: 0 10px 18px rgba(0, 0, 0, .22);
    }

    #pendingCalculation {
      display: none;
      margin-top: 8px;
      color: var(--warn);
      font-size: 12px;
      font-variant-numeric: tabular-nums;
    }

    #calculateButton {
      width: 100%;
    }

    .path-rule-option[hidden] {
      display: none;
    }

    #axisTurnDegreeGroup {
      display: none;
    }

    #axisTurnDegreeGroup.visible {
      display: block;
    }

    #stats {
      position: absolute;
      left: 14px;
      bottom: 14px;
      max-width: min(560px, calc(100% - 28px));
      padding: 10px 12px;
      border: 1px solid rgba(255, 255, 255, .12);
      border-radius: 8px;
      background: rgba(15, 17, 21, .84);
      color: var(--muted);
      font-size: 12px;
      backdrop-filter: blur(6px);
    }

    #playbackPrime {
      display: none;
      position: absolute;
      top: 14px;
      left: 50%;
      transform: translateX(-50%);
      max-width: min(620px, calc(100% - 28px));
      padding: 9px 12px;
      border: 1px solid rgba(255, 255, 255, .14);
      border-radius: 8px;
      background: rgba(15, 17, 21, .86);
      color: var(--warn);
      font-size: 13px;
      font-variant-numeric: tabular-nums;
      text-align: center;
      backdrop-filter: blur(6px);
      pointer-events: none;
    }

    #loadingOverlay {
      display: none;
      position: absolute;
      left: 50%;
      top: 50%;
      z-index: 6;
      transform: translate(-50%, -50%);
      padding: 12px 14px;
      border: 1px solid rgba(255, 255, 255, .16);
      border-radius: 8px;
      background: rgba(15, 17, 21, .9);
      color: var(--warn);
      font-size: 13px;
      font-variant-numeric: tabular-nums;
      pointer-events: none;
      backdrop-filter: blur(6px);
    }

    #markerTooltip {
      display: none;
      position: absolute;
      z-index: 4;
      max-width: min(260px, calc(100% - 28px));
      padding: 7px 9px;
      border: 1px solid rgba(255, 255, 255, .16);
      border-radius: 6px;
      background: rgba(15, 17, 21, .9);
      color: var(--warn);
      font-size: 12px;
      font-variant-numeric: tabular-nums;
      pointer-events: none;
      transform: translate(12px, 12px);
      backdrop-filter: blur(6px);
    }

    #errorBox {
      display: none;
      position: absolute;
      inset: 20px;
      max-width: 720px;
      height: fit-content;
      margin: auto;
      padding: 16px;
      border: 1px solid #8f554f;
      border-radius: 8px;
      background: #291c1d;
      color: #ffd9d5;
    }

    #helpPopup {
      display: none;
      position: absolute;
      right: 18px;
      top: 18px;
      z-index: 5;
      width: min(420px, calc(100% - 36px));
      max-height: calc(100% - 36px);
      overflow: auto;
      padding: 14px;
      border: 1px solid rgba(255, 255, 255, .16);
      border-radius: 8px;
      background: rgba(19, 22, 27, .96);
      color: var(--text);
      box-shadow: 0 18px 60px rgba(0, 0, 0, .45);
      backdrop-filter: blur(8px);
    }

    #helpPopup h2 {
      margin: 0 0 8px;
      font-size: 16px;
      letter-spacing: 0;
    }

    #helpPopup p {
      margin: 0 0 8px;
      color: var(--muted);
    }

    #helpPopup ul {
      margin: 0;
      padding-left: 18px;
    }

    #helpPopup li {
      margin-bottom: 6px;
    }

    #helpPopup strong {
      color: var(--text);
    }

    .popup-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 8px;
    }

    #closeHelp {
      width: 28px;
      min-width: 28px;
      height: 28px;
      min-height: 28px;
      padding: 0;
    }

    .value {
      color: var(--text);
      font-variant-numeric: tabular-nums;
      min-width: 128px;
      text-align: right;
      white-space: nowrap;
    }

    @media (max-width: 820px) {
      #app {
        grid-template-columns: 1fr;
        grid-template-rows: minmax(220px, 45vh) minmax(0, 1fr);
      }

      aside {
        order: 2;
        border-right: 0;
        border-top: 1px solid var(--line);
      }

      main {
        order: 1;
      }
    }
  </style>
</head>
<body>
  <div id="app">
    <aside>
      <h1>Prime Playground</h1>
      <div class="meta">Generated $generated_at. Drag to orbit, wheel to zoom, right-drag to pan.</div>

      <div class="calculate-strip">
        <button id="calculateButton" class="primary" type="button">Calculate</button>
        <div id="pendingCalculation">Pending calculation</div>
      </div>

      <fieldset>
        <legend>Playback</legend>
        <div class="button-row three">
          <button id="playButton" class="primary" type="button">Play</button>
          <button id="resetPathButton" type="button">Reset Path</button>
          <button id="resetButton" type="button">Reset View</button>
        </div>
        <label class="row">
          <span>Speed</span>
          <span class="value"><span id="speedValue">8,010</span><span id="speedUnit"> seg/s</span></span>
          <input id="speed" type="range" min="1" max="10010" step="1" value="8010">
          <input id="speedNumber" type="number" min="1" max="10000" step="1" value="8010">
        </label>
        <label class="row">
          <span>Marker count</span>
          <span class="value"><span id="limitValue">$default_limit</span></span>
          <input id="limit" type="range" min="$min_limit" max="$max_limit" step="1" value="$default_limit">
          <input id="limitNumber" type="number" min="$min_limit" max="$max_limit" step="1" value="$default_limit">
        </label>
        <label class="row">
          <span>Browser memory budget</span>
          <span class="value"><span id="memoryValue">$max_memory_gb</span> GiB</span>
          <input id="memoryLimitGb" type="number" min="0.05" max="256" step="0.05" value="$max_memory_gb">
        </label>
        <div class="memory-readout" aria-live="polite">
          <div id="estimatedBrowserMemory">Estimated browser RAM: --</div>
        </div>
        <div class="checks">
          <label class="check"><input id="unlimitedMemory" type="checkbox" $unlimited_checked> Disable browser memory cap</label>
        </div>
      </fieldset>

      <fieldset>
        <legend>Path Rules</legend>
        <label class="check"><input id="realtimePathRules" type="checkbox"> Realtime</label>
        <div class="field">
          <span class="label-title">
            <label for="rule">Prime turn rule</label>
            <button class="help-trigger" type="button" data-help="rule" aria-label="Explain prime turn rule">?</button>
          </span>
          <select id="rule">
            <option value="prime90">Prime Z turn [Flat]</option>
            <option value="gapAngle">Prime gap angle [Flat]</option>
            <option value="gapAngleXYZ">Prime gap angle X/Y/Z [3D]</option>
            <option value="moduloAxis">Prime modulo X/Y/Z turn [3D]</option>
            <option value="primeCycleZXY">Prime Z/X/Y cycle [3D]</option>
            <option value="equation">Equation preset</option>
          </select>
        </div>
        <label id="useAxisTurnDegreesGroup" class="check path-rule-option"><input id="useAxisTurnDegrees" type="checkbox"> Use per-axis turn degrees</label>
        <div id="axisTurnDegreeGroup">
          <label class="row">
            <span>X turn degree</span>
            <span class="value"><span id="turnDegreeXValue">90</span> deg</span>
            <input id="turnDegreeX" type="range" min="-360" max="360" step="1" value="90">
          </label>
          <label class="row">
            <span>Y turn degree</span>
            <span class="value"><span id="turnDegreeYValue">90</span> deg</span>
            <input id="turnDegreeY" type="range" min="-360" max="360" step="1" value="90">
          </label>
          <label class="row">
            <span>Z turn degree</span>
            <span class="value"><span id="turnDegreeZValue">90</span> deg</span>
            <input id="turnDegreeZ" type="range" min="-360" max="360" step="1" value="90">
          </label>
        </div>
        <div id="turnDegreeGroup" class="field row path-rule-option">
          <span class="label-title">
            <label for="turnDegree">Turn degree</label>
            <button class="help-trigger" type="button" data-help="turnDegree" aria-label="Explain turn degree">?</button>
          </span>
          <span class="value"><span id="turnDegreeValue">90</span> deg</span>
          <input id="turnDegree" type="range" min="0" max="360" step="1" value="90">
        </div>
        <div id="equationGroup" class="field path-rule-option">
          <span class="label-title">
            <label for="equation">Equation preset</label>
            <button class="help-trigger" type="button" data-help="equation" aria-label="Explain equation preset">?</button>
          </span>
          <select id="equation">
            <option value="lissajousCurve">Lissajous curve</option>
            <option value="roseCurve">Rose curve</option>
            <option value="archimedeanSpiral">Archimedean spiral</option>
            <option value="logarithmicSpiral">Logarithmic spiral inspired</option>
            <option value="fermatSpiral">Fermat spiral</option>
            <option value="goldenAnglePhyllotaxis">Golden angle phyllotaxis</option>
            <option value="harmonicOscillator">Harmonic oscillator</option>
            <option value="epicycloidMotion">Epicycloid-style motion</option>
            <option value="fourierWaveSum">Fourier-style wave sum</option>
            <option value="primeNumberTheorem">Prime number theorem inspired</option>
            <option value="custom">Custom</option>
          </select>
        </div>
        <div id="equationSourceGroup" class="field path-rule-option" hidden>
          <span class="label-title">
            <label for="customAxisEquation">Axis equation</label>
            <button class="help-trigger" type="button" data-help="customEquation" aria-label="Explain equation">?</button>
          </span>
          <textarea id="customAxisEquation" spellcheck="false">Math.sin(n * 0.13), Math.sin(primeIndex * 0.21), Math.cos(sum * 0.00017)</textarea>
          <span class="label-title">
            <label for="customAngleEquation">Angle equation</label>
          </span>
          <textarea id="customAngleEquation" spellcheck="false">(Math.sin(n * 0.08) + Math.cos(primeIndex * 0.11)) * Math.PI / 3</textarea>
          <span id="customEquationStatus" class="field-note">Enter three comma-separated axis expressions and one angle expression.</span>
        </div>
        <div class="field">
          <span class="label-title">
            <label for="stepMode">Step length</label>
            <button class="help-trigger" type="button" data-help="stepMode" aria-label="Explain step length">?</button>
          </span>
          <select id="stepMode">
            <option value="constant">Constant</option>
            <option value="gapScaled" selected>Prime gap scaled</option>
            <option value="digitSum">Digit sum scaled</option>
            <option value="logarithmic">Logarithmic</option>
          </select>
        </div>
        <div id="zModeGroup" class="field path-rule-option">
          <span class="label-title">
            <label for="zMode">Additional Z movement</label>
            <button class="help-trigger" type="button" data-help="zMode" aria-label="Explain additional Z movement">?</button>
          </span>
          <select id="zMode">
            <option value="none">None</option>
            <option value="primeGap">Prime gaps</option>
            <option value="digitSum">Digit sum wave</option>
            <option value="moduloWave">Modulo wave</option>
            <option value="equation">Equation height</option>
          </select>
        </div>
        <div id="forceFlattenGroup" class="field path-rule-option">
          <span class="label-title">
            <label for="forceFlatten">Force flatten</label>
            <button class="help-trigger" type="button" data-help="forceFlatten" aria-label="Explain force flatten">?</button>
          </span>
          <select id="forceFlatten">
            <option value="none" selected>None</option>
            <option value="x">X axis to 0 (YZ plane)</option>
            <option value="y">Y axis to 0 (XZ plane)</option>
            <option value="z">Z axis to 0 (XY plane)</option>
          </select>
        </div>
      </fieldset>

      <fieldset>
        <legend>
          <span class="label-title">
            <span>Sphere Mapping</span>
            <button class="help-trigger" type="button" data-help="sphereMapping" aria-label="Explain sphere mapping">?</button>
          </span>
        </legend>
        <label class="check"><input id="mapToSphere" type="checkbox"> Map to sphere</label>
        <div id="sphereOptions" hidden>
          <label class="row">
            <span>Sphere radius</span>
            <span class="value"><span id="sphereRadiusValue">50</span></span>
            <input id="sphereRadius" type="range" min="1" max="5000" step="1" value="50">
            <input id="sphereRadiusNumber" type="number" min="1" max="5000" step="1" value="50">
          </label>
          <label>
            <span>Start axis</span>
            <select id="sphereStartAxis">
              <option value="positiveZ" selected>+Z axis</option>
              <option value="positiveY">+Y axis</option>
              <option value="negativeY">-Y axis</option>
              <option value="positiveX">+X axis</option>
              <option value="negativeX">-X axis</option>
              <option value="negativeZ">-Z axis</option>
            </select>
          </label>
          <label class="check"><input id="showBoundingSphere" type="checkbox" checked> Bounding sphere</label>
          <label class="check"><input id="solidBoundingSphere" type="checkbox"> Solid color</label>
          <label id="sphereColorGroup" class="row" hidden>
            <span>Sphere color</span>
            <input id="sphereColor" type="color" value="#7db5ff">
          </label>
        </div>
      </fieldset>

      <fieldset>
        <legend>Visuals</legend>
        <label class="row">
          <span>Zoom</span>
          <span class="value"><span id="zoomValue">2.70</span>x</span>
          <input id="zoom" type="range" min="0.10" max="400.00" step="0.10" value="2.70">
        </label>
        <div class="field">
          <span class="label-title">
            <label for="colorMode">Line color mode</label>
            <button class="help-trigger" type="button" data-help="colorMode" aria-label="Explain color mode">?</button>
          </span>
          <select id="colorMode">
            <option value="orangeMarker">Orange marker</option>
            <option value="height">By height</option>
            <option value="distance">By distance</option>
            <option value="age" selected>By segment age</option>
            <option value="density">By density</option>
          </select>
        </div>
        <div class="field">
          <span class="label-title">
            <label for="markerColorMode">Marker color mode</label>
            <button class="help-trigger" type="button" data-help="colorMode" aria-label="Explain marker color mode">?</button>
          </span>
          <select id="markerColorMode">
            <option value="orangeMarker">Orange marker</option>
            <option value="height">By height</option>
            <option value="distance">By distance</option>
            <option value="age" selected>By segment age</option>
            <option value="density">By density</option>
          </select>
        </div>
        <label class="row">
          <span>Line thickness</span>
          <span class="value"><span id="lineWidthValue">0.500</span></span>
          <input id="lineWidth" type="range" min="0.500" max="3.000" step="0.001" value="0.500">
        </label>
        <label class="row">
          <span>Prime marker size</span>
          <span class="value"><span id="markerSizeValue">1.000</span>x</span>
          <input id="markerSize" type="range" min="0.001" max="4.000" step="0.001" value="1.000">
        </label>
        <label class="check"><input id="showEndpoints" type="checkbox" checked> Start and end points</label>
        <label>
          <span>Endpoint shape</span>
          <select id="endpointShape">
            <option value="sphere">Spheres</option>
            <option value="cube">Cubes</option>
            <option value="diamond" selected>Diamonds</option>
          </select>
        </label>
        <label class="row">
          <span>Endpoint size</span>
          <span class="value"><span id="endpointSizeValue">1.00</span>x</span>
          <input id="endpointSize" type="range" min="0.01" max="5.00" step="0.01" value="1.00">
        </label>
        <label class="row">
          <span>Endpoint start color</span>
          <input id="endpointStartColor" type="color" value="#0000ff">
        </label>
        <label class="row">
          <span>Endpoint end color</span>
          <input id="endpointEndColor" type="color" value="#ff0000">
        </label>
        <div class="checks">
          <label class="check"><input id="showXY" type="checkbox"> XY grid</label>
          <label class="check"><input id="showXZ" type="checkbox" checked> XZ grid</label>
          <label class="check"><input id="showYZ" type="checkbox"> YZ grid</label>
          <label class="check"><input id="showLines" type="checkbox" checked> Prime lines</label>
          <label class="check"><input id="showMarkers" type="checkbox" checked> Prime markers</label>
          <label class="check"><input id="showMarkerHover" type="checkbox" checked> Prime number on marker hover</label>
          <label class="check"><input id="wrapCube" type="checkbox" checked> Bounding cube</label>
          <label class="check"><input id="tintCubeSides" type="checkbox" checked> Tint cube sides</label>
        </div>
        <label>
          <span>Grid scale</span>
          <select id="gridSquareSize">
            <option value="auto">Auto fit</option>
            <option value="10">10 digits</option>
            <option value="100">100 digits</option>
            <option value="500">500 digits</option>
            <option value="1000">1k digits</option>
            <option value="10000">10k digits</option>
          </select>
        </label>
        <label>
          <span>Grid center</span>
          <select id="gridCenterMode">
            <option value="path">Center visible path</option>
            <option value="origin" selected>Center grid on 0</option>
          </select>
        </label>
      </fieldset>

      <fieldset>
        <legend>
          <span class="label-title">
            <span>Performance</span>
            <button class="help-trigger" type="button" data-help="performance" aria-label="Explain performance options">?</button>
          </span>
        </legend>
        <div class="checks">
          <label class="check"><input id="perfPointMarkers" type="checkbox" checked> Point-sprite prime markers</label>
          <label class="check"><input id="perfLeanRenderer" type="checkbox" checked> Lower pixel ratio / lean renderer</label>
          <label class="check"><input id="perfFastOrbit" type="checkbox"> Fast orbit marker decimation</label>
        </div>
      </fieldset>

      <fieldset>
        <legend>
          <span class="label-title">
            <span>Screenshot</span>
            <button class="help-trigger" type="button" data-help="screenshot" aria-label="Explain screenshot options">?</button>
          </span>
        </legend>
        <label>
          <span>Resolution</span>
          <select id="screenshotResolution">
            <option value="1920x1080">1080p</option>
            <option value="2560x1440" selected>1440p</option>
            <option value="3840x2160">2160p</option>
          </select>
        </label>
        <label>
          <span>Info placement</span>
          <select id="screenshotInfoPlacement">
            <option value="below" selected>Below render</option>
            <option value="overlay">On render</option>
          </select>
        </label>
        <div class="checks">
          <label class="check"><input id="screenshotIncludeStats" type="checkbox" checked> Include stats</label>
          <label class="check"><input id="screenshotIncludeRule" type="checkbox" checked> Include rule/equations</label>
          <label class="check"><input id="screenshotIncludeSphere" type="checkbox" checked> Include sphere info</label>
        </div>
        <div class="button-row single">
          <button id="screenshotButton" type="button">Capture PNG</button>
        </div>
        <div class="button-row single">
          <button id="recordGifButton" type="button">Record GIF</button>
        </div>
      </fieldset>

      <fieldset>
        <legend>Settings</legend>
        <div class="button-row">
          <button id="saveSettingsButton" type="button">Save Now</button>
          <button id="clearSettingsButton" type="button">Clear Saved</button>
        </div>
        <div class="settings-grid">
          <label>
            Preset name
            <input id="presetName" type="text" maxlength="48" placeholder="example: gap spiral">
          </label>
          <label>
            Load preset
            <select id="presetSelect"></select>
          </label>
          <div class="button-row three">
            <button id="savePresetButton" type="button">Save</button>
            <button id="loadPresetButton" type="button">Load</button>
            <button id="deletePresetButton" type="button">Delete</button>
          </div>
        </div>
      </fieldset>
    </aside>

    <main>
      <canvas id="scene"></canvas>
      <div id="loadingOverlay">Calculating path...</div>
      <div id="playbackPrime"></div>
      <div id="markerTooltip"></div>
      <div id="stats">Preparing scene...</div>
      <div id="errorBox"></div>
      <div id="helpPopup" role="dialog" aria-modal="true" aria-labelledby="helpTitle">
        <div class="popup-head">
          <h2 id="helpTitle">Help</h2>
          <button id="closeHelp" type="button" aria-label="Close help">x</button>
        </div>
        <div id="helpBody"></div>
      </div>
    </main>
  </div>

  <script type="importmap">
    {
      "imports": {
        "three": "./vendor/three/build/three.module.js",
        "three/addons/": "./vendor/three/examples/jsm/"
      }
    }
  </script>
  <script type="module">
    import * as THREE from "three";
    import { OrbitControls } from "three/addons/controls/OrbitControls.js";
    import { Line2 } from "three/addons/lines/Line2.js";
    import { LineGeometry } from "three/addons/lines/LineGeometry.js";
    import { LineMaterial } from "three/addons/lines/LineMaterial.js";

    const GENERATED_MAX_LIMIT = $max_limit;
    const DEFAULT_LIMIT = $default_limit;
    const DEFAULT_MEMORY_GB = $max_memory_gb;
    const BROWSER_BYTES_PER_MARKER_ESTIMATE = $bytes_per_marker;
    const BYTES_PER_GIB = 1024 * 1024 * 1024;
    const HARD_UNLIMITED_INPUT_MAX = 1000000000;
    const SETTINGS_KEY = "prime3d.currentSettings.v1";
    const PRESETS_KEY = "prime3d.presets.v1";
    function readPortableStorageToken() {
      try {
        return new URLSearchParams(window.location.hash.slice(1)).get("storageToken");
      } catch (error) {
        return null;
      }
    }
    const PORTABLE_STORAGE_TOKEN = readPortableStorageToken();
    const PORTABLE_STORAGE_URL = ["http:", "https:"].includes(window.location.protocol) && PORTABLE_STORAGE_TOKEN
      ? "/__prime_playground_storage__"
      : null;
    let portableStorage = null;

    let canvas = document.getElementById("scene");
    function readInitialLeanRenderer() {
      try {
        const raw = window.localStorage.getItem(SETTINGS_KEY);
        const settings = raw ? JSON.parse(raw) : null;
        return Boolean(settings && settings.perfLeanRenderer);
      } catch (error) {
        console.warn("Unable to read initial renderer settings", error);
        return false;
      }
    }

    function createRenderer(lean = false) {
      const nextRenderer = new THREE.WebGLRenderer({
        canvas,
        antialias: !lean,
        preserveDrawingBuffer: !lean
      });
      nextRenderer.setPixelRatio(lean ? 1 : Math.min(window.devicePixelRatio || 1, 2));
      nextRenderer.setClearColor(0x101114, 1);
      nextRenderer.userData = { lean };
      return nextRenderer;
    }

    let renderer = createRenderer(readInitialLeanRenderer());

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(55, 1, 0.1, 100000);
    function createControls() {
      const nextControls = new OrbitControls(camera, renderer.domElement);
      nextControls.enableDamping = true;
      nextControls.dampingFactor = 0.08;
      nextControls.screenSpacePanning = true;
      return nextControls;
    }

    let controls = createControls();

    const refs = {
      playButton: document.getElementById("playButton"),
      calculateButton: document.getElementById("calculateButton"),
      pendingCalculation: document.getElementById("pendingCalculation"),
      resetPathButton: document.getElementById("resetPathButton"),
      resetButton: document.getElementById("resetButton"),
      speed: document.getElementById("speed"),
      speedNumber: document.getElementById("speedNumber"),
      speedValue: document.getElementById("speedValue"),
      speedUnit: document.getElementById("speedUnit"),
      zoom: document.getElementById("zoom"),
      zoomValue: document.getElementById("zoomValue"),
      limit: document.getElementById("limit"),
      limitNumber: document.getElementById("limitNumber"),
      limitValue: document.getElementById("limitValue"),
      memoryLimitGb: document.getElementById("memoryLimitGb"),
      memoryValue: document.getElementById("memoryValue"),
      estimatedBrowserMemory: document.getElementById("estimatedBrowserMemory"),
      unlimitedMemory: document.getElementById("unlimitedMemory"),
      rule: document.getElementById("rule"),
      useAxisTurnDegreesGroup: document.getElementById("useAxisTurnDegreesGroup"),
      useAxisTurnDegrees: document.getElementById("useAxisTurnDegrees"),
      axisTurnDegreeGroup: document.getElementById("axisTurnDegreeGroup"),
      turnDegreeGroup: document.getElementById("turnDegreeGroup"),
      turnDegree: document.getElementById("turnDegree"),
      turnDegreeValue: document.getElementById("turnDegreeValue"),
      turnDegreeX: document.getElementById("turnDegreeX"),
      turnDegreeXValue: document.getElementById("turnDegreeXValue"),
      turnDegreeY: document.getElementById("turnDegreeY"),
      turnDegreeYValue: document.getElementById("turnDegreeYValue"),
      turnDegreeZ: document.getElementById("turnDegreeZ"),
      turnDegreeZValue: document.getElementById("turnDegreeZValue"),
      realtimePathRules: document.getElementById("realtimePathRules"),
      equationGroup: document.getElementById("equationGroup"),
      equation: document.getElementById("equation"),
      equationSourceGroup: document.getElementById("equationSourceGroup"),
      customAxisEquation: document.getElementById("customAxisEquation"),
      customAngleEquation: document.getElementById("customAngleEquation"),
      customEquationStatus: document.getElementById("customEquationStatus"),
      stepMode: document.getElementById("stepMode"),
      zModeGroup: document.getElementById("zModeGroup"),
      zMode: document.getElementById("zMode"),
      forceFlattenGroup: document.getElementById("forceFlattenGroup"),
      forceFlatten: document.getElementById("forceFlatten"),
      mapToSphere: document.getElementById("mapToSphere"),
      sphereOptions: document.getElementById("sphereOptions"),
      sphereRadius: document.getElementById("sphereRadius"),
      sphereRadiusNumber: document.getElementById("sphereRadiusNumber"),
      sphereRadiusValue: document.getElementById("sphereRadiusValue"),
      sphereStartAxis: document.getElementById("sphereStartAxis"),
      showBoundingSphere: document.getElementById("showBoundingSphere"),
      solidBoundingSphere: document.getElementById("solidBoundingSphere"),
      sphereColorGroup: document.getElementById("sphereColorGroup"),
      sphereColor: document.getElementById("sphereColor"),
      colorMode: document.getElementById("colorMode"),
      markerColorMode: document.getElementById("markerColorMode"),
      lineWidth: document.getElementById("lineWidth"),
      lineWidthValue: document.getElementById("lineWidthValue"),
      markerSize: document.getElementById("markerSize"),
      markerSizeValue: document.getElementById("markerSizeValue"),
      endpointShape: document.getElementById("endpointShape"),
      endpointSize: document.getElementById("endpointSize"),
      endpointSizeValue: document.getElementById("endpointSizeValue"),
      endpointStartColor: document.getElementById("endpointStartColor"),
      endpointEndColor: document.getElementById("endpointEndColor"),
      showXY: document.getElementById("showXY"),
      showXZ: document.getElementById("showXZ"),
      showYZ: document.getElementById("showYZ"),
      gridSquareSize: document.getElementById("gridSquareSize"),
      gridCenterMode: document.getElementById("gridCenterMode"),
      showLines: document.getElementById("showLines"),
      showMarkers: document.getElementById("showMarkers"),
      showMarkerHover: document.getElementById("showMarkerHover"),
      showEndpoints: document.getElementById("showEndpoints"),
      wrapCube: document.getElementById("wrapCube"),
      tintCubeSides: document.getElementById("tintCubeSides"),
      perfPointMarkers: document.getElementById("perfPointMarkers"),
      perfFastOrbit: document.getElementById("perfFastOrbit"),
      perfLeanRenderer: document.getElementById("perfLeanRenderer"),
      screenshotResolution: document.getElementById("screenshotResolution"),
      screenshotInfoPlacement: document.getElementById("screenshotInfoPlacement"),
      screenshotIncludeStats: document.getElementById("screenshotIncludeStats"),
      screenshotIncludeRule: document.getElementById("screenshotIncludeRule"),
      screenshotIncludeSphere: document.getElementById("screenshotIncludeSphere"),
      screenshotButton: document.getElementById("screenshotButton"),
      recordGifButton: document.getElementById("recordGifButton"),
      saveSettingsButton: document.getElementById("saveSettingsButton"),
      clearSettingsButton: document.getElementById("clearSettingsButton"),
      presetName: document.getElementById("presetName"),
      presetSelect: document.getElementById("presetSelect"),
      savePresetButton: document.getElementById("savePresetButton"),
      loadPresetButton: document.getElementById("loadPresetButton"),
      deletePresetButton: document.getElementById("deletePresetButton"),
      helpPopup: document.getElementById("helpPopup"),
      helpTitle: document.getElementById("helpTitle"),
      helpBody: document.getElementById("helpBody"),
      closeHelp: document.getElementById("closeHelp"),
      loadingOverlay: document.getElementById("loadingOverlay"),
      playbackPrime: document.getElementById("playbackPrime"),
      markerTooltip: document.getElementById("markerTooltip"),
      stats: document.getElementById("stats"),
      errorBox: document.getElementById("errorBox")
    };

    const SETTING_IDS = [
      "speed", "zoom", "limitNumber", "memoryLimitGb", "unlimitedMemory",
      "rule", "useAxisTurnDegrees", "turnDegree", "turnDegreeX", "turnDegreeY", "turnDegreeZ",
      "realtimePathRules",
      "equation", "customAxisEquation", "customAngleEquation", "stepMode", "zMode", "forceFlatten", "mapToSphere", "sphereRadius",
      "sphereRadiusNumber", "sphereStartAxis", "showBoundingSphere", "solidBoundingSphere", "sphereColor",
      "colorMode", "markerColorMode", "lineWidth",
      "markerSize", "showXY", "showXZ", "showYZ", "showLines", "showMarkers",
      "gridSquareSize", "gridCenterMode",
      "showMarkerHover", "showEndpoints", "endpointShape", "endpointSize", "endpointStartColor",
      "endpointEndColor", "wrapCube", "tintCubeSides",
      "perfPointMarkers", "perfFastOrbit", "perfLeanRenderer",
      "screenshotResolution", "screenshotInfoPlacement", "screenshotIncludeStats",
      "screenshotIncludeRule", "screenshotIncludeSphere"
    ];

    const RESET_SETTING_DEFAULTS = {
      lineWidth: "0.500",
      markerSize: "1.000"
    };

    const HELP_TEXT = {
      rule: {
        title: "Prime Turn Rule",
        intro: "Controls how prime numbers change the current heading vector.",
        items: [
          ["Prime Z turn [Flat]", "Rotates the heading around the Z axis by the selected Turn degree after every prime. This usually makes a flat X/Y point cloud because rotating around Z keeps the path in the horizontal plane."],
          ["Prime gap angle [Flat]", "Also rotates around the Z axis, but the angle comes from the prime gap instead of the Turn degree slider. The equation is angle = ((primeGap % 12) + 1) * Math.PI / 12."],
          ["Prime gap angle X/Y/Z [3D]", "Uses the same prime-gap angle equation, angle = ((primeGap % 12) + 1) * Math.PI / 12, but it changes the turn axis with axis = [\"x\", \"y\", \"z\"][(primeIndex - 1) % 3]. That means the first prime-gap turn uses X, the next uses Y, the next uses Z, and then the cycle repeats."],
          ["Prime modulo X/Y/Z turn [3D]", "Chooses the turn axis from the prime value: n % 3 === 0 uses X, n % 3 === 1 uses Y, and n % 3 === 2 uses Z. Because the current path only places prime points, the X case is rare after prime 3 because larger primes are not divisible by 3."],
          ["Prime Z/X/Y cycle [3D]", "Points the heading toward Z, then X, then Y, repeating for each prime. The target axis also flips sign every full cycle, so later cycles use negative directions and fold the path back through space."],
          ["Equation preset", "Computes both a changing turn axis and a changing turn angle from the current prime. This is usually the most 3D option because most equation axes include X, Y, and Z components."]
        ]
      },
      turnDegree: {
        title: "Turn Degree",
        intro: "Sets the angle for axis-based prime turn rules.",
        items: [
          ["Default 90", "Matches quarter-turn behavior."],
          ["Positive values", "Rotate in the normal axis direction."],
          ["Negative values", "Rotate in the reverse axis direction."]
        ]
      },
      equation: {
        title: "Equation Preset",
        intro: "Used when Prime turn rule is set to Equation preset. Additional Z movement can also use equation height.",
        items: [
          ["Lissajous curve", "Combines sine waves with different frequencies to create looping, woven motion."],
          ["Rose curve", "Uses polar rose-inspired repetition that tends to create petal-like turns."],
          ["Archimedean spiral", "Uses steady prime-index growth for an outward-feeling twist."],
          ["Logarithmic spiral inspired", "Uses logarithmic growth as a slow-changing phase modifier."],
          ["Prime number theorem inspired", "Uses logarithmic scaling tied to the rough density of primes."],
          ["Custom", "Uses the separate Axis equation and Angle equation boxes."]
        ]
      },
      customEquation: {
        title: "Equation",
        intro: "Shows the axis and angle equations used for calculation. Preset equations can be edited temporarily; selecting another preset reloads that preset's original equations.",
        items: [
          ["Axis", "Enter three comma-separated expressions for the turn axis."],
          ["Angle", "Enter one expression for the turn angle in radians."],
          ["Allowed names", "Expressions can use n, primeIndex, primeGap, sum, Math.PI, Math.E, and Math functions such as sin, cos, log, min, max, abs, sqrt, and pow."],
          ["Validation", "The viewer parses the equation before calculating the path and shows an error if the format or expression cannot be parsed."]
        ]
      },
      stepMode: {
        title: "Step Length",
        intro: "Controls how far each prime advances from the previous point.",
        items: [
          ["Constant", "Every prime advances by the same distance."],
          ["Prime gap scaled", "Steps grow with the gap between consecutive prime markers."],
          ["Digit sum scaled", "Step length increases with the sum of digits in n."],
          ["Logarithmic", "Step length grows slowly as n increases."]
        ]
      },
      zMode: {
        title: "Additional Z Movement",
        intro: "Adds vertical movement on top of the heading. It is disabled when the selected prime turn rule already uses the Z axis.",
        items: [
          ["None", "No extra vertical movement beyond any Z component produced by the heading."],
          ["Prime gaps", "Prime markers rise according to prime gap size."],
          ["Digit sum wave", "Digit sum creates small positive and negative vertical waves."],
          ["Modulo wave", "Uses a sine wave from n for smooth vertical oscillation."],
          ["Equation height", "Prime markers use prime-index cosine height."]
        ]
      },
      forceFlatten: {
        title: "Force Flatten",
        intro: "Projects the calculated point cloud onto a fixed plane after each step.",
        items: [
          ["None", "Keeps the full calculated 3D path."],
          ["X axis to 0", "Forces each point's X coordinate to 0, leaving the path on the Y/Z plane."],
          ["Y axis to 0", "Forces each point's Y coordinate to 0, leaving the path on the X/Z plane."],
          ["Z axis to 0", "Forces each point's Z coordinate to 0, leaving the path on the X/Y plane."]
        ]
      },
      sphereMapping: {
        title: "Sphere Mapping",
        intro: "Maps the prime walk onto the surface of a centered sphere after the normal path rule chooses movement.",
        items: [
          ["Map to sphere", "Walks along the sphere surface instead of through free 3D space."],
          ["Sphere radius", "Controls the radius of the centered sphere used for the mapped walk. The slider and number box stay synchronized."],
          ["Start axis", "Chooses which positive or negative X, Y, or Z axis the first point starts on."],
          ["Bounding sphere", "Shows or hides the sphere guide without changing the mapped path."],
          ["Solid color", "Makes the bounding sphere an opaque surface and reveals a color choice for it. It is unavailable while Force flatten is enabled."],
          ["Sphere color", "Chooses the color of the opaque bounding sphere."],
          ["Force flatten", "Still runs after sphere mapping, so flattening can project the spherical result onto a flat plane."]
        ]
      },
      colorMode: {
        title: "Color Mode",
        intro: "Controls how colors are assigned along the path or marker cloud.",
        items: [
          ["Orange marker", "Prime marker points use the orange marker color."],
          ["By height", "Color shifts according to Z position."],
          ["By distance", "Color shifts according to distance from the path center."],
          ["By segment age", "Color shifts from early to late segments."],
          ["By density", "Color shifts from sparse blue/cyan through yellow/orange/red where pre-flatten path space is crowded."]
        ]
      },
      performance: {
        title: "Performance Options",
        intro: "Controls rendering tradeoffs for large paths and smoother interaction.",
        items: [
          ["Point-sprite prime markers", "Trades 3D sphere markers for flat GPU point sprites, which is much faster at high counts but less sculpted up close."],
          ["Lower pixel ratio / lean renderer", "Renders fewer pixels and disables extra buffer smoothing, improving motion at the cost of sharper edges."],
          ["Fast orbit marker decimation", "Temporarily shows fewer markers while dragging the camera, then restores full detail when movement settles."]
        ]
      },
      screenshot: {
        title: "Screenshot Options",
        intro: "Captures the current 3D scene as a PNG, or records the Play animation as a GIF, at the selected output resolution.",
        items: [
          ["Resolution", "Sets the PNG render size. The default is 1440p, which exports a 2560 x 1440 image."],
          ["Info placement", "Adds selected information either in a panel on the render or in a separate band below it."],
          ["Include stats", "Adds the live stats text shown in the lower-left render window."],
          ["Include rule/equations", "Adds the current rule settings, and includes axis and angle equations when Equation preset is active."],
          ["Include sphere info", "Adds sphere-mapping radius, start axis, bounding-sphere, solid-color, and flattening details."],
          ["Record GIF", "Starts the Play animation from the beginning and records frames from the current camera, including camera moves made while recording."]
        ]
      }
    };

    const state = {
      playing: false,
      drawCursor: 0,
      renderedDrawCount: 0,
      totalPoints: 0,
      baseDistance: 40,
      pathBounds: null,
      statsBase: "",
      orbiting: false,
      orbitIdleTimer: null,
      appliedPlaybackSettings: null,
      calculationPending: false,
      calculating: false,
      recordingGif: false,
      realtimeCalculationTimer: null
    };

    let fullLine = null;
    let activeLine = null;
    let markerMesh = null;
    let fastMarkerMesh = null;
    let endpointMesh = null;
    let cubeEdges = null;
    let cubeSides = null;
    let sphereGuide = null;
    let markerPointIndices = [];
    let markerPrimeNumbers = [];
    let markerPrimeIndices = [];
    let currentPath = null;
    let axesHelper = null;
    const planes = { xy: null, xz: null, yz: null };
    const clock = new THREE.Clock();
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    const markerPointScale = { value: 1 };
    let lastHelpTrigger = null;

    function showError(message) {
      refs.errorBox.style.display = "block";
      refs.errorBox.textContent = message;
      console.error(message);
    }

    function clearError() {
      refs.errorBox.style.display = "none";
      refs.errorBox.textContent = "";
    }

    window.addEventListener("error", (event) => {
      showError(event.message || "The viewer encountered a script error.");
    });

    function flashButton(button, text) {
      const original = button.textContent;
      button.textContent = text;
      window.setTimeout(() => {
        button.textContent = original;
      }, 900);
    }

    function storageGet(key, fallback) {
      try {
        if (portableStorage && Object.prototype.hasOwnProperty.call(portableStorage, key)) {
          return portableStorage[key];
        }
        const raw = window.localStorage.getItem(key);
        return raw ? JSON.parse(raw) : fallback;
      } catch (error) {
        console.warn("Unable to read localStorage", error);
        return fallback;
      }
    }

    function storageSet(key, value) {
      try {
        if (portableStorage) portableStorage[key] = value;
        window.localStorage.setItem(key, JSON.stringify(value));
        if (PORTABLE_STORAGE_URL) {
          fetch(PORTABLE_STORAGE_URL, {
            method: "PUT",
            headers: { "Content-Type": "application/json", "X-Prime-Storage-Token": PORTABLE_STORAGE_TOKEN },
            body: JSON.stringify({ key, value })
          }).catch((error) => console.warn("Unable to save portable settings", error));
        }
        return true;
      } catch (error) {
        showError("Unable to save settings. Browser storage may be full or disabled.");
        console.error(error);
        return false;
      }
    }

    function collectSettings() {
      const settings = {};
      SETTING_IDS.forEach((id) => {
        const element = document.getElementById(id);
        if (!element) return;
        settings[id] = element.type === "checkbox" ? element.checked : element.value;
      });
      return settings;
    }

    function applySettings(settings) {
      if (!settings || typeof settings !== "object") return;
      SETTING_IDS.forEach((id) => {
        if (id in RESET_SETTING_DEFAULTS) {
          const resetElement = document.getElementById(id);
          if (resetElement) resetElement.value = RESET_SETTING_DEFAULTS[id];
          return;
        }
        if (!(id in settings)) return;
        const element = document.getElementById(id);
        if (!element) return;
        if (element.type === "checkbox") {
          element.checked = Boolean(settings[id]);
          return;
        }
        const value = String(settings[id]);
        if (element.tagName === "SELECT") {
          const hasOption = Array.from(element.options).some((option) => option.value === value);
          if (hasOption) element.value = value;
          return;
        }
        element.value = value;
      });
    }

    function saveCurrentSettings() {
      return storageSet(SETTINGS_KEY, collectSettings());
    }

    function readPresets() {
      const presets = storageGet(PRESETS_KEY, {});
      return presets && typeof presets === "object" && !Array.isArray(presets) ? presets : {};
    }

    function writePresets(presets) {
      return storageSet(PRESETS_KEY, presets);
    }

    function updatePresetSelect() {
      const presets = readPresets();
      const names = Object.keys(presets).sort((a, b) => a.localeCompare(b));
      refs.presetSelect.replaceChildren();
      const empty = document.createElement("option");
      empty.value = "";
      empty.textContent = names.length ? "Select a preset" : "No presets saved";
      refs.presetSelect.appendChild(empty);
      names.forEach((name) => {
        const option = document.createElement("option");
        option.value = name;
        option.textContent = name;
        refs.presetSelect.appendChild(option);
      });
    }

    function selectedPresetName() {
      return refs.presetName.value.trim() || refs.presetSelect.value.trim();
    }

    function savePreset() {
      const name = selectedPresetName();
      if (!name) {
        flashButton(refs.savePresetButton, "Name?");
        return;
      }
      const presets = readPresets();
      presets[name] = collectSettings();
      if (writePresets(presets)) {
        refs.presetName.value = "";
        updatePresetSelect();
        refs.presetSelect.value = name;
        flashButton(refs.savePresetButton, "Saved");
      }
    }

    function loadPreset() {
      const name = refs.presetSelect.value;
      const preset = readPresets()[name];
      if (!preset) {
        flashButton(refs.loadPresetButton, "Pick one");
        return;
      }
      applySettings(preset);
      normalizeLimitControls(true);
      normalizeSphereControls();
      syncEquationControlState();
      syncManualTurnControlState();
      syncZMovementControlState();
      syncSphereMappingControlState();
      rebuildRendererForPerformance();
      updateLabels();
      syncPendingCalculationState();
      flashButton(refs.loadPresetButton, "Loaded");
    }

    function deletePreset() {
      const name = refs.presetSelect.value;
      const presets = readPresets();
      if (!name || !presets[name]) {
        flashButton(refs.deletePresetButton, "Pick one");
        return;
      }
      delete presets[name];
      if (writePresets(presets)) {
        updatePresetSelect();
        flashButton(refs.deletePresetButton, "Deleted");
      }
    }

    function helpDialogIsOpen() {
      return refs.helpPopup.style.display === "block";
    }

    function helpFocusableElements() {
      return Array.from(refs.helpPopup.querySelectorAll("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])"))
        .filter((element) => !element.disabled && element.offsetParent !== null);
    }

    function openHelp(topic, trigger = null) {
      const help = HELP_TEXT[topic];
      if (!help) return;
      lastHelpTrigger = trigger;
      refs.helpTitle.textContent = help.title;
      refs.helpBody.replaceChildren();
      const intro = document.createElement("p");
      intro.textContent = help.intro;
      refs.helpBody.appendChild(intro);
      const list = document.createElement("ul");
      help.items.forEach(([name, detail]) => {
        const item = document.createElement("li");
        const strong = document.createElement("strong");
        strong.textContent = name + ": ";
        item.appendChild(strong);
        item.append(document.createTextNode(detail));
        list.appendChild(item);
      });
      refs.helpBody.appendChild(list);
      refs.helpPopup.style.display = "block";
      window.requestAnimationFrame(() => {
        refs.closeHelp.focus();
      });
    }

    function closeHelp({ restoreFocus = true } = {}) {
      const wasOpen = helpDialogIsOpen();
      refs.helpPopup.style.display = "none";
      if (wasOpen && restoreFocus && lastHelpTrigger && document.contains(lastHelpTrigger)) {
        lastHelpTrigger.focus();
      }
    }

    function trapHelpDialogFocus(event) {
      if (!helpDialogIsOpen() || event.key !== "Tab") return;
      const focusable = helpFocusableElements();
      if (!focusable.length) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    function disposeObject(object) {
      if (!object) return;
      scene.remove(object);
      if (object.children) {
        object.children.forEach((child) => {
          if (child.geometry) child.geometry.dispose();
          if (child.material) {
            if (Array.isArray(child.material)) {
              child.material.forEach((material) => material.dispose());
            } else {
              child.material.dispose();
            }
          }
        });
      }
      if (object.geometry) object.geometry.dispose();
      if (object.material) {
        if (Array.isArray(object.material)) {
          object.material.forEach((material) => material.dispose());
        } else {
          object.material.dispose();
        }
      }
    }

    function formatCount(value) {
      return Math.round(value).toLocaleString("en-US");
    }

    function readMemoryLimitGb() {
      const parsed = Number(refs.memoryLimitGb.value);
      if (!Number.isFinite(parsed) || parsed <= 0) return DEFAULT_MEMORY_GB;
      return Math.min(256, Math.max(0.05, parsed));
    }

    function maxCountFromMemory() {
      const bytes = readMemoryLimitGb() * BYTES_PER_GIB;
      return Math.max(2, Math.floor(bytes / BROWSER_BYTES_PER_MARKER_ESTIMATE));
    }

    function effectiveMaxCount() {
      return refs.unlimitedMemory.checked ? HARD_UNLIMITED_INPUT_MAX : maxCountFromMemory();
    }

    function activeLimit() {
      const parsed = Number(refs.limitNumber.value);
      if (!Number.isFinite(parsed)) return DEFAULT_LIMIT;
      return Math.floor(parsed);
    }

    function storageRemove(key) {
      try {
        if (portableStorage) delete portableStorage[key];
        window.localStorage.removeItem(key);
        if (PORTABLE_STORAGE_URL) {
          fetch(PORTABLE_STORAGE_URL, {
            method: "PUT",
            headers: { "Content-Type": "application/json", "X-Prime-Storage-Token": PORTABLE_STORAGE_TOKEN },
            body: JSON.stringify({ key, value: null })
          }).catch((error) => console.warn("Unable to clear portable settings", error));
        }
      } catch (error) {
        console.warn("Unable to clear settings", error);
      }
    }

    async function hydratePortableStorage() {
      if (!PORTABLE_STORAGE_URL) return;
      try {
        const response = await fetch(PORTABLE_STORAGE_URL, {
          cache: "no-store",
          headers: { "X-Prime-Storage-Token": PORTABLE_STORAGE_TOKEN }
        });
        if (!response.ok) return;
        const saved = await response.json();
        if (!saved || typeof saved !== "object" || Array.isArray(saved)) return;
        portableStorage = saved;
        Object.entries(saved).forEach(([key, value]) => {
          window.localStorage.setItem(key, JSON.stringify(value));
        });
      } catch (error) {
        console.warn("Unable to load portable settings", error);
      }
    }

    function activeSphereRadius() {
      const parsed = Number(refs.sphereRadiusNumber.value || refs.sphereRadius.value);
      if (!Number.isFinite(parsed)) return 50;
      return Math.max(1, Math.min(5000, parsed));
    }

    function normalizeSphereControls() {
      const radius = activeSphereRadius();
      refs.sphereRadius.value = String(radius);
      refs.sphereRadiusNumber.value = String(radius);
      refs.sphereRadiusValue.textContent = formatCount(radius);
    }

    function normalizeLimitControls(clampCurrent = true) {
      const memoryGb = readMemoryLimitGb();
      refs.memoryLimitGb.value = memoryGb.toFixed(2);
      refs.memoryValue.textContent = memoryGb.toFixed(2);

      const maxCount = effectiveMaxCount();
      let nextLimit = Math.max(2, activeLimit());
      if (clampCurrent && !refs.unlimitedMemory.checked) {
        nextLimit = Math.min(nextLimit, maxCount);
      }
      nextLimit = Math.min(nextLimit, HARD_UNLIMITED_INPUT_MAX);

      const sliderMax = refs.unlimitedMemory.checked
        ? Math.max(GENERATED_MAX_LIMIT, nextLimit)
        : maxCount;
      refs.limit.max = String(sliderMax);
      refs.limitNumber.max = refs.unlimitedMemory.checked ? String(HARD_UNLIMITED_INPUT_MAX) : String(maxCount);
      refs.limit.value = String(Math.min(nextLimit, sliderMax));
      refs.limitNumber.value = String(nextLimit);
      updateLabels();
    }

    function estimatedBrowserMemoryGb(markerCount = activeLimit()) {
      return Math.max(0, markerCount) * BROWSER_BYTES_PER_MARKER_ESTIMATE / BYTES_PER_GIB;
    }

    function formatMemoryGb(value) {
      if (!Number.isFinite(value)) return "unavailable";
      return value.toFixed(2) + " GiB";
    }

    function refreshBrowserMemoryReadout() {
      refs.estimatedBrowserMemory.textContent =
        "Estimated browser RAM: " + formatMemoryGb(estimatedBrowserMemoryGb());
    }

    function sieve(limit) {
      const prime = new Uint8Array(limit + 1);
      prime.fill(1);
      prime[0] = false;
      if (limit >= 1) prime[1] = false;
      for (let n = 2; n * n <= limit; n += 1) {
        if (!prime[n]) continue;
        for (let multiple = n * n; multiple <= limit; multiple += n) {
          prime[multiple] = false;
        }
      }
      return prime;
    }

    function primeUpperBound(count) {
      if (count < 6) return 15;
      const n = Number(count);
      return Math.ceil(n * (Math.log(n) + Math.log(Math.log(n)))) + 8;
    }

    function firstPrimes(count) {
      const target = Math.max(2, Math.floor(count));
      let bound = primeUpperBound(target);
      while (true) {
        const table = sieve(bound);
        const primes = [];
        for (let n = 2; n <= bound && primes.length < target; n += 1) {
          if (table[n] === 1) primes.push(n);
        }
        if (primes.length >= target) return primes;
        bound *= 2;
      }
    }

    function digitSum(n) {
      let total = 0;
      let value = n;
      while (value > 0) {
        total += value % 10;
        value = Math.floor(value / 10);
      }
      return total;
    }

    function rotateHeading(heading, axis, angle) {
      const normalizedAxis = axis.clone().normalize();
      return heading.clone().applyAxisAngle(normalizedAxis, angle).normalize();
    }

    function turnAxisForHeading(heading, requestedAxis) {
      const normalizedHeading = heading.clone().normalize();
      const normalizedAxis = requestedAxis.clone().normalize();
      if (Math.abs(normalizedHeading.dot(normalizedAxis)) < 0.999) return requestedAxis;

      const axes = [
        new THREE.Vector3(1, 0, 0),
        new THREE.Vector3(0, 1, 0),
        new THREE.Vector3(0, 0, 1)
      ];
      const preferredIndex = Math.max(0, axes.findIndex((axis) => Math.abs(axis.dot(normalizedAxis)) > 0.999));
      for (let offset = 1; offset <= axes.length; offset += 1) {
        const axis = axes[(preferredIndex + offset) % axes.length];
        if (Math.abs(normalizedHeading.dot(axis)) < 0.999) return axis;
      }
      return requestedAxis;
    }

    function rotateHeadingForTurn(heading, axis, angle) {
      return rotateHeading(heading, turnAxisForHeading(heading, axis), angle);
    }

    function stepLength(n, primeGap, mode) {
      if (mode === "gapScaled") {
        return 0.7 + Math.min(primeGap, 30) * 0.12;
      }
      if (mode === "digitSum") {
        return 0.55 + digitSum(n) * 0.08;
      }
      if (mode === "logarithmic") {
        return 0.35 + Math.log(n + 1) * 0.32;
      }
      return 1;
    }

    const CUSTOM_EQUATION_FUNCTIONS = {
      "Math.abs": Math.abs,
      "Math.acos": Math.acos,
      "Math.asin": Math.asin,
      "Math.atan": Math.atan,
      "Math.atan2": Math.atan2,
      "Math.ceil": Math.ceil,
      "Math.cos": Math.cos,
      "Math.exp": Math.exp,
      "Math.floor": Math.floor,
      "Math.log": Math.log,
      "Math.max": Math.max,
      "Math.min": Math.min,
      "Math.pow": Math.pow,
      "Math.round": Math.round,
      "Math.sin": Math.sin,
      "Math.sqrt": Math.sqrt,
      "Math.tan": Math.tan
    };

    const CUSTOM_EQUATION_CONSTANTS = {
      "Math.E": Math.E,
      "Math.PI": Math.PI
    };

    const EQUATION_PRESETS = {
      lissajousCurve: {
        label: "Lissajous curve",
        source: "axis = [Math.sin(n * 0.13), Math.sin(primeIndex * 0.21), Math.cos(sum * 0.00017)]\nangle = (Math.sin(n * 0.08) + Math.cos(primeIndex * 0.11)) * Math.PI / 3"
      },
      roseCurve: {
        label: "Rose curve",
        source: "axis = [Math.cos(primeIndex * 0.15) * Math.sin(primeIndex * 0.03), Math.cos(primeIndex * 0.15) * Math.cos(primeIndex * 0.03), Math.sin(n * 0.02)]\nangle = Math.cos(primeIndex * 0.15) * Math.PI / 2"
      },
      archimedeanSpiral: {
        label: "Archimedean spiral",
        source: "axis = [Math.sin(primeIndex * 0.04), Math.cos(primeIndex * 0.04), Math.sin(n * 0.01)]\nangle = (primeIndex * 0.002 + 0.1) * Math.PI"
      },
      logarithmicSpiral: {
        label: "Logarithmic spiral inspired",
        source: "axis = [Math.sin(primeIndex * 0.035 + Math.log(n + 1) * 0.8), Math.cos(primeIndex * 0.021 + Math.log(n + 1) * 1.1), Math.sin(primeGap * 0.31 + Math.log(n + 1) * 0.4)]\nangle = (Math.sin(Math.log(n + 1) * 2.2) + Math.cos(primeIndex * 0.017)) * Math.PI / 3"
      },
      fermatSpiral: {
        label: "Fermat spiral",
        source: "axis = [Math.sin(Math.sqrt(primeIndex + 1) * 0.45), Math.cos(Math.sqrt(primeIndex + 1) * 0.45), Math.sin(n * 0.015)]\nangle = Math.sqrt(primeIndex + 1) * Math.PI / 32"
      },
      goldenAnglePhyllotaxis: {
        label: "Golden angle phyllotaxis",
        source: "axis = [Math.sin(primeIndex * 2.399963), Math.cos(primeIndex * 2.399963), Math.sin(Math.sqrt(primeIndex + 1) * 0.25)]\nangle = Math.sqrt(primeIndex + 1) * Math.PI / 24"
      },
      harmonicOscillator: {
        label: "Harmonic oscillator",
        source: "axis = [Math.sin(n * 0.04), Math.cos(n * 0.04), Math.sin(primeIndex * 0.04)]\nangle = Math.sin(n * 0.04) * Math.PI / 2"
      },
      epicycloidMotion: {
        label: "Epicycloid-style motion",
        source: "axis = [Math.cos(primeIndex * 0.05) + Math.cos(primeIndex * 0.17), Math.sin(primeIndex * 0.05) + Math.sin(primeIndex * 0.17), Math.sin(n * 0.01)]\nangle = (Math.sin(primeIndex * 0.05) + Math.sin(primeIndex * 0.17)) * Math.PI / 3"
      },
      fourierWaveSum: {
        label: "Fourier-style wave sum",
        source: "axis = [Math.sin(n * 0.03) + Math.sin(n * 0.09) / 2, Math.cos(primeIndex * 0.05) + Math.cos(primeIndex * 0.15) / 2, Math.sin(sum * 0.0002)]\nangle = (Math.sin(n * 0.03) + Math.sin(n * 0.09) / 2) * Math.PI / 2"
      },
      primeNumberTheorem: {
        label: "Prime number theorem inspired",
        source: "axis = [Math.sin(n / Math.log(n + 1) * 0.01), Math.cos(primeIndex / Math.log(n + 1) * 0.15), Math.sin(sum / Math.log(n + 1) * 0.00003)]\nangle = Math.PI / Math.log(n + 1)"
      }
    };

    function equationPartsFromSource(source) {
      const match = String(source || "").trim().match(/^axis\s*=\s*\[([\s\S]+)\]\s*;?\s*(?:\r?\n|;)\s*angle\s*=\s*([\s\S]+?)\s*;?$$/);
      if (!match) throw new Error("Equation must contain an axis and angle expression.");
      return { axis: match[1], angle: match[2] };
    }

    function selectedEquationSource() {
      return "axis = [" + refs.customAxisEquation.value + "]\nangle = " + refs.customAngleEquation.value;
    }

    function setEquationSourceFromSelectedPreset() {
      const preset = EQUATION_PRESETS[refs.equation.value];
      if (preset) {
        const parts = equationPartsFromSource(preset.source);
        refs.customAxisEquation.value = parts.axis;
        refs.customAngleEquation.value = parts.angle;
      }
    }

    function equationSourceStatusLabel() {
      const preset = EQUATION_PRESETS[refs.equation.value];
      if (!preset) return "Equation format is valid.";
      return selectedEquationSource() === preset.source
        ? "Preset equation format is valid."
        : "Modified equation format is valid.";
    }

    function tokenizeCustomExpression(source) {
      const tokens = [];
      let index = 0;
      while (index < source.length) {
        const char = source[index];
        if (/\s/.test(char)) {
          index += 1;
          continue;
        }
        if (/[0-9.]/.test(char)) {
          const match = source.slice(index).match(/^(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?/i);
          if (!match) throw new Error("Invalid number near '" + source.slice(index, index + 12) + "'.");
          tokens.push({ type: "number", value: Number(match[0]) });
          index += match[0].length;
          continue;
        }
        if (/[A-Za-z_$$]/.test(char)) {
          const match = source.slice(index).match(/^[A-Za-z_$$][A-Za-z0-9_$$]*(?:\.[A-Za-z_$$][A-Za-z0-9_$$]*)?/);
          tokens.push({ type: "identifier", value: match[0] });
          index += match[0].length;
          continue;
        }
        const three = source.slice(index, index + 3);
        if (three === "===" || three === "!==") {
          tokens.push({ type: "operator", value: three });
          index += 3;
          continue;
        }
        const two = source.slice(index, index + 2);
        if (["<=", ">=", "==", "!="].includes(two)) {
          tokens.push({ type: "operator", value: two });
          index += 2;
          continue;
        }
        if ("+-*/%()?:,<>".includes(char)) {
          tokens.push({ type: "operator", value: char });
          index += 1;
          continue;
        }
        throw new Error("Unsupported character '" + char + "'.");
      }
      tokens.push({ type: "eof", value: "" });
      return tokens;
    }

    function customExpressionParser(source) {
      const tokens = tokenizeCustomExpression(source);
      let index = 0;

      function peek(value = null) {
        const token = tokens[index];
        return value === null ? token : token.value === value;
      }

      function consume(value = null) {
        const token = tokens[index];
        if (value !== null && token.value !== value) {
          throw new Error("Expected '" + value + "' but found '" + token.value + "'.");
        }
        index += 1;
        return token;
      }

      function parseExpression() {
        return parseConditional();
      }

      function parseConditional() {
        const condition = parseComparison();
        if (!peek("?")) return condition;
        consume("?");
        const whenTrue = parseExpression();
        consume(":");
        const whenFalse = parseExpression();
        return (env) => condition(env) ? whenTrue(env) : whenFalse(env);
      }

      function parseComparison() {
        let left = parseAdditive();
        while (["<", "<=", ">", ">=", "==", "!=", "===", "!=="].includes(peek().value)) {
          const operator = consume().value;
          const previous = left;
          const right = parseAdditive();
          left = (env) => {
            const a = previous(env);
            const b = right(env);
            if (operator === "<") return a < b;
            if (operator === "<=") return a <= b;
            if (operator === ">") return a > b;
            if (operator === ">=") return a >= b;
            if (operator === "==" || operator === "===") return a === b;
            return a !== b;
          };
        }
        return left;
      }

      function parseAdditive() {
        let left = parseMultiplicative();
        while (peek("+") || peek("-")) {
          const operator = consume().value;
          const previous = left;
          const right = parseMultiplicative();
          left = operator === "+"
            ? (env) => previous(env) + right(env)
            : (env) => previous(env) - right(env);
        }
        return left;
      }

      function parseMultiplicative() {
        let left = parseUnary();
        while (peek("*") || peek("/") || peek("%")) {
          const operator = consume().value;
          const previous = left;
          const right = parseUnary();
          if (operator === "*") left = (env) => previous(env) * right(env);
          else if (operator === "/") left = (env) => previous(env) / right(env);
          else left = (env) => previous(env) % right(env);
        }
        return left;
      }

      function parseUnary() {
        if (peek("+")) {
          consume("+");
          const value = parseUnary();
          return (env) => Number(value(env));
        }
        if (peek("-")) {
          consume("-");
          const value = parseUnary();
          return (env) => -Number(value(env));
        }
        return parsePrimary();
      }

      function parsePrimary() {
        const token = peek();
        if (token.type === "number") {
          consume();
          return () => token.value;
        }
        if (token.type === "identifier") {
          consume();
          const name = token.value;
          if (peek("(")) {
            const fn = CUSTOM_EQUATION_FUNCTIONS[name];
            if (!fn) throw new Error("Unsupported function '" + name + "'.");
            consume("(");
            const args = [];
            if (!peek(")")) {
              do {
                args.push(parseExpression());
                if (!peek(",")) break;
                consume(",");
              } while (!peek(")"));
            }
            consume(")");
            return (env) => fn(...args.map((arg) => Number(arg(env))));
          }
          if (name in CUSTOM_EQUATION_CONSTANTS) return () => CUSTOM_EQUATION_CONSTANTS[name];
          if (["n", "primeIndex", "primeGap", "sum"].includes(name)) return (env) => env[name];
          throw new Error("Unsupported name '" + name + "'.");
        }
        if (peek("(")) {
          consume("(");
          const value = parseExpression();
          consume(")");
          return value;
        }
        throw new Error("Unexpected token '" + token.value + "'.");
      }

      const expression = parseExpression();
      if (peek().type !== "eof") throw new Error("Unexpected token '" + peek().value + "'.");
      return expression;
    }

    function splitCustomAxisComponents(axisSource) {
      const parts = [];
      let depth = 0;
      let start = 0;
      for (let index = 0; index < axisSource.length; index += 1) {
        const char = axisSource[index];
        if (char === "(") depth += 1;
        else if (char === ")") depth -= 1;
        else if (char === "," && depth === 0) {
          parts.push(axisSource.slice(start, index).trim());
          start = index + 1;
        }
        if (depth < 0) throw new Error("Mismatched parentheses in axis expression.");
      }
      if (depth !== 0) throw new Error("Mismatched parentheses in axis expression.");
      parts.push(axisSource.slice(start).trim());
      return parts;
    }

    function parseCustomEquation(source) {
      const trimmed = String(source || "").trim();
      const match = trimmed.match(/^axis\s*=\s*\[([\s\S]+)\]\s*;?\s*(?:\r?\n|;)\s*angle\s*=\s*([\s\S]+?)\s*;?$$/);
      if (!match) {
        throw new Error("Equation must use: axis = [x, y, z] on one line and angle = expression on the next line.");
      }
      const axisParts = splitCustomAxisComponents(match[1]);
      if (axisParts.length !== 3 || axisParts.some((part) => !part)) {
        throw new Error("Custom axis must contain exactly three expressions: axis = [x, y, z].");
      }
      const axisExpressions = axisParts.map((part) => customExpressionParser(part));
      const angleExpression = customExpressionParser(match[2]);
      return {
        axis(env) {
          const values = axisExpressions.map((expression) => Number(expression(env)));
          if (values.some((value) => !Number.isFinite(value))) {
            throw new Error("Custom axis produced a non-finite value.");
          }
          return new THREE.Vector3(values[0], values[1], values[2]);
        },
        angle(env) {
          const value = Number(angleExpression(env));
          if (!Number.isFinite(value)) throw new Error("Custom angle produced a non-finite value.");
          return value;
        }
      };
    }

    function updateCustomEquationStatus() {
      if (!refs.customEquationStatus) return;
      if (refs.rule.value !== "equation") {
        refs.customEquationStatus.textContent = "Enter three comma-separated axis expressions and one angle expression.";
        refs.customEquationStatus.style.color = "";
        return;
      }
      try {
        const parsed = parseCustomEquation(selectedEquationSource());
        const testEnv = { n: 5, primeIndex: 3, primeGap: 2, sum: 5 };
        parsed.axis(testEnv);
        parsed.angle(testEnv);
        refs.customEquationStatus.textContent = equationSourceStatusLabel();
        refs.customEquationStatus.style.color = "var(--ok)";
      } catch (error) {
        refs.customEquationStatus.textContent = error.message;
        refs.customEquationStatus.style.color = "var(--warn)";
      }
    }

    function zMovement(n, primeIndex, primeGap, sum, mode) {
      if (mode === "primeGap") {
        return Math.min(primeGap, 30) * 0.12;
      }
      if (mode === "digitSum") {
        return ((sum % 9) - 4) * 0.055;
      }
      if (mode === "moduloWave") {
        return Math.sin(n * 0.42) * 0.16;
      }
      if (mode === "equation") {
        return Math.cos((primeIndex + 1) * 0.7) * 0.42;
      }
      return 0;
    }

    function turnRadians() {
      return turnDegreesFromControl(refs.turnDegree) * Math.PI / 180;
    }

    function turnDegreesFromControl(control) {
      const parsed = Number(control.value);
      const min = Number(control.min);
      const max = Number(control.max);
      const lower = Number.isFinite(min) ? min : 0;
      const upper = Number.isFinite(max) ? max : 360;
      const degrees = Number.isFinite(parsed) ? Math.max(lower, Math.min(upper, parsed)) : 90;
      control.value = String(degrees);
      return degrees;
    }

    function turnRadiansForAxis(axisName) {
      if (!refs.useAxisTurnDegrees.checked) return turnRadians();
      const control = axisName === "x"
        ? refs.turnDegreeX
        : axisName === "y"
          ? refs.turnDegreeY
          : refs.turnDegreeZ;
      return turnDegreesFromControl(control) * Math.PI / 180;
    }

    function turnRadiansForAxisVector(axis) {
      const absX = Math.abs(axis.x);
      const absY = Math.abs(axis.y);
      const absZ = Math.abs(axis.z);
      if (absX >= absY && absX >= absZ) return turnRadiansForAxis("x");
      if (absY >= absX && absY >= absZ) return turnRadiansForAxis("y");
      return turnRadiansForAxis("z");
    }

    function usesTurnDegree(rule) {
      return rule === "prime90" ||
        rule === "moduloAxis" ||
        Boolean(cycleRuleOrder(rule));
    }

    function ruleIsFlat(rule) {
      return rule === "prime90" || rule === "gapAngle";
    }

    function ruleUsesZAxis(rule) {
      if (rule === "prime90" || rule === "gapAngle" || rule === "gapAngleXYZ" || rule === "moduloAxis") {
        return true;
      }
      const cycleOrder = cycleRuleOrder(rule);
      if (cycleOrder) return cycleOrder.includes("z");
      return false;
    }

    function activeZMode() {
      return ruleUsesZAxis(refs.rule.value) ? "none" : refs.zMode.value;
    }

    function applyForceFlatten(position) {
      if (refs.forceFlatten.value === "x") position.x = 0;
      if (refs.forceFlatten.value === "y") position.y = 0;
      if (refs.forceFlatten.value === "z") position.z = 0;
      return position;
    }

    function flattenedDisplayPoint(position) {
      return applyForceFlatten(position.clone());
    }

    function axisByName(name) {
      if (name === "x") return new THREE.Vector3(1, 0, 0);
      if (name === "y") return new THREE.Vector3(0, 1, 0);
      return new THREE.Vector3(0, 0, 1);
    }

    function signedAxisByName(name, sign) {
      return axisByName(name).multiplyScalar(sign < 0 ? -1 : 1);
    }

    function primeGapTurnAngle(primeGap) {
      return ((primeGap % 12) + 1) * Math.PI / 12;
    }

    function turnHeadingTowardAxis(heading, targetAxis, angle, fallbackAxis = null) {
      const current = heading.clone();
      if (current.lengthSq() < 0.0001) return targetAxis.clone().normalize();
      current.normalize();
      const target = targetAxis.clone().normalize();
      const cross = new THREE.Vector3().crossVectors(current, target);
      if (cross.lengthSq() < 0.0001) {
        if (current.dot(target) > 0) return target;
        const fallback = fallbackAxis ? fallbackAxis.clone() : turnAxisForHeading(current, target);
        return rotateHeading(current, fallback, angle);
      }
      return rotateHeading(current, cross.normalize(), angle);
    }

    function cycleTargetAxisForPrime(order, primeIndex) {
      const zeroIndex = Math.max(0, primeIndex - 1);
      const sign = Math.floor(zeroIndex / order.length) % 2 === 0 ? 1 : -1;
      return signedAxisByName(order[zeroIndex % order.length], sign);
    }

    function cycleHeadingForPrime(order, primeIndex, heading) {
      const targetAxis = cycleTargetAxisForPrime(order, primeIndex);
      if (primeIndex <= 1) return targetAxis;
      const turnAngle = turnRadiansForAxis(order[(primeIndex - 1) % order.length]);
      return turnHeadingTowardAxis(heading, targetAxis, turnAngle);
    }

    function cycleRuleOrder(rule) {
      if (rule === "primeCycleZXY") return ["z", "x", "y"];
      return null;
    }

    function initialHeadingForRule(rule) {
      const cycleOrder = cycleRuleOrder(rule);
      if (cycleOrder) return cycleTargetAxisForPrime(cycleOrder, 1);
      return new THREE.Vector3(1, 0, 0);
    }

    function nextHeadingForPrime(heading, n, primeIndex, primeGap, sum, activeEquation) {
      if (refs.rule.value === "prime90") {
        return rotateHeadingForTurn(heading, new THREE.Vector3(0, 0, 1), turnRadiansForAxis("z"));
      }
      if (refs.rule.value === "gapAngle") {
        return rotateHeadingForTurn(heading, new THREE.Vector3(0, 0, 1), primeGapTurnAngle(primeGap));
      }
      if (refs.rule.value === "gapAngleXYZ") {
        const gapAxis = axisByName(["x", "y", "z"][(primeIndex - 1) % 3]);
        return rotateHeadingForTurn(heading, gapAxis, primeGapTurnAngle(primeGap));
      }
      if (refs.rule.value === "moduloAxis") {
        const axis = n % 3 === 0
          ? new THREE.Vector3(1, 0, 0)
          : n % 3 === 1
            ? new THREE.Vector3(0, 1, 0)
            : new THREE.Vector3(0, 0, 1);
        return rotateHeadingForTurn(heading, axis, turnRadiansForAxisVector(axis));
      }
      if (cycleRuleOrder(refs.rule.value)) {
        return cycleHeadingForPrime(cycleRuleOrder(refs.rule.value), primeIndex, heading);
      }
      if (refs.rule.value === "equation") {
        const env = { n, primeIndex, primeGap, sum };
        return rotateHeading(heading, activeEquation.axis(env), activeEquation.angle(env));
      }
      return heading;
    }

    function tangentDirection(direction, spherePosition) {
      const normal = spherePosition.clone().normalize();
      const tangent = direction.clone().sub(normal.clone().multiplyScalar(direction.dot(normal)));
      if (tangent.lengthSq() >= 0.0001) return tangent.normalize();
      const fallback = Math.abs(normal.y) < 0.95
        ? new THREE.Vector3(0, 1, 0)
        : new THREE.Vector3(1, 0, 0);
      return fallback.sub(normal.clone().multiplyScalar(fallback.dot(normal))).normalize();
    }

    function sphereStartPosition(radius) {
      if (refs.sphereStartAxis.value === "negativeY") return new THREE.Vector3(0, -radius, 0);
      if (refs.sphereStartAxis.value === "positiveX") return new THREE.Vector3(radius, 0, 0);
      if (refs.sphereStartAxis.value === "negativeX") return new THREE.Vector3(-radius, 0, 0);
      if (refs.sphereStartAxis.value === "negativeZ") return new THREE.Vector3(0, 0, -radius);
      if (refs.sphereStartAxis.value === "positiveY") return new THREE.Vector3(0, radius, 0);
      return new THREE.Vector3(0, 0, radius);
    }

    function colorForDensity(value, maxValue) {
      const color = new THREE.Color();
      const safeValue = Math.max(0, Number.isFinite(value) ? value : 0);
      const safeMax = Math.max(safeValue, Number.isFinite(maxValue) ? maxValue : 0, 1);
      const t = Math.log1p(safeValue) / Math.log1p(safeMax);
      color.setHSL(0.58 - t * 0.56, 0.88, 0.55);
      return color;
    }

    function colorForPoint(meta, bounds, colorMode, total, densityKind = "line") {
      const color = new THREE.Color();
      if (colorMode === "height") {
        const range = Math.max(bounds.maxZ - bounds.minZ, 0.0001);
        const t = (meta.z - bounds.minZ) / range;
        color.setHSL(0.58 - t * 0.44, 0.85, 0.56);
        return color;
      }
      if (colorMode === "distance") {
        const t = Math.min(1, meta.distance / Math.max(bounds.maxDistance, 0.0001));
        color.setHSL(0.78 - t * 0.66, 0.8, 0.55);
        return color;
      }
      if (colorMode === "age") {
        const t = meta.index / Math.max(total - 1, 1);
        color.setHSL(0.04 + t * 0.55, 0.82, 0.58);
        return color;
      }
      if (colorMode === "density") {
        if (densityKind === "marker") {
          return colorForDensity(meta.markerDensity, bounds.maxMarkerDensity);
        }
        return colorForDensity(meta.lineDensity, bounds.maxLineDensity);
      }
      return color.set(0xffd166);
    }

    function densityCellSize(bounds, count) {
      const targetCellsPerAxis = Math.max(8, Math.min(80, Math.cbrt(Math.max(2, count)) * 1.45));
      return Math.max(0.0001, (bounds.densityMaxDim || bounds.maxDim || 1) / targetCellsPerAxis);
    }

    function densityCellForMeta(meta, bounds, cellSize) {
      const origin = bounds.densityMin || { x: 0, y: 0, z: 0 };
      return {
        x: Math.floor(((Number.isFinite(meta.densityX) ? meta.densityX : meta.x) - origin.x) / cellSize),
        y: Math.floor(((Number.isFinite(meta.densityY) ? meta.densityY : meta.y) - origin.y) / cellSize),
        z: Math.floor(((Number.isFinite(meta.densityZ) ? meta.densityZ : meta.z) - origin.z) / cellSize)
      };
    }

    function densityCellKey(x, y, z) {
      return x + "," + y + "," + z;
    }

    function incrementDensityCell(map, key) {
      map.set(key, (map.get(key) || 0) + 1);
    }

    function forEachLineDensityCell(startMeta, endMeta, bounds, cellSize, callback) {
      const sx = Number.isFinite(startMeta.densityX) ? startMeta.densityX : startMeta.x;
      const sy = Number.isFinite(startMeta.densityY) ? startMeta.densityY : startMeta.y;
      const sz = Number.isFinite(startMeta.densityZ) ? startMeta.densityZ : startMeta.z;
      const ex = Number.isFinite(endMeta.densityX) ? endMeta.densityX : endMeta.x;
      const ey = Number.isFinite(endMeta.densityY) ? endMeta.densityY : endMeta.y;
      const ez = Number.isFinite(endMeta.densityZ) ? endMeta.densityZ : endMeta.z;
      const dx = ex - sx;
      const dy = ey - sy;
      const dz = ez - sz;
      const distance = Math.sqrt(dx * dx + dy * dy + dz * dz);
      const samples = Math.max(1, Math.min(24, Math.ceil(distance / cellSize)));
      const visited = new Set();
      for (let step = 0; step <= samples; step += 1) {
        const t = step / samples;
        const meta = {
          densityX: sx + dx * t,
          densityY: sy + dy * t,
          densityZ: sz + dz * t,
          x: sx + dx * t,
          y: sy + dy * t,
          z: sz + dz * t
        };
        const cell = densityCellForMeta(meta, bounds, cellSize);
        const key = densityCellKey(cell.x, cell.y, cell.z);
        if (!visited.has(key)) {
          visited.add(key);
          callback(key);
        }
      }
    }

    function ensureDensityMetrics(path) {
      if (!path || path.densityMetricsReady) return;
      const bounds = path.bounds;
      const pointMeta = path.pointMeta;
      const cellSize = densityCellSize(bounds, Math.max(pointMeta.length, path.primePoints.length));

      pointMeta.forEach((meta) => {
        meta.lineDensity = 0;
        meta.markerDensity = 0;
      });

      const markerCells = path.primePoints.map((marker) =>
        densityCellForMeta(pointMeta[marker.pointIndex], bounds, cellSize)
      );
      const markerCellCounts = new Map();
      markerCells.forEach((cell) => {
        incrementDensityCell(markerCellCounts, densityCellKey(cell.x, cell.y, cell.z));
      });

      let maxMarkerDensity = 0;
      markerCells.forEach((cell, sourceIndex) => {
        let density = 0;
        for (let dx = -1; dx <= 1; dx += 1) {
          for (let dy = -1; dy <= 1; dy += 1) {
            for (let dz = -1; dz <= 1; dz += 1) {
              density += markerCellCounts.get(densityCellKey(cell.x + dx, cell.y + dy, cell.z + dz)) || 0;
            }
          }
        }
        density = Math.max(0, density - 1);
        const marker = path.primePoints[sourceIndex];
        pointMeta[marker.pointIndex].markerDensity = density;
        maxMarkerDensity = Math.max(maxMarkerDensity, density);
      });

      const lineCellCounts = new Map();
      for (let index = 1; index < pointMeta.length; index += 1) {
        forEachLineDensityCell(pointMeta[index - 1], pointMeta[index], bounds, cellSize, (key) => {
          incrementDensityCell(lineCellCounts, key);
        });
      }

      let maxLineDensity = 0;
      for (let index = 1; index < pointMeta.length; index += 1) {
        let segmentDensity = 0;
        forEachLineDensityCell(pointMeta[index - 1], pointMeta[index], bounds, cellSize, (key) => {
          segmentDensity = Math.max(segmentDensity, lineCellCounts.get(key) || 0);
        });
        segmentDensity = Math.max(0, segmentDensity - 1);
        pointMeta[index - 1].lineDensity = Math.max(pointMeta[index - 1].lineDensity, segmentDensity);
        pointMeta[index].lineDensity = Math.max(pointMeta[index].lineDensity, segmentDensity);
        maxLineDensity = Math.max(maxLineDensity, segmentDensity);
      }

      bounds.maxLineDensity = maxLineDensity;
      bounds.maxMarkerDensity = maxMarkerDensity;
      path.densityCellSize = cellSize;
      path.densityMetricsReady = true;
    }

    function buildPath() {
      if (refs.mapToSphere.checked) return buildSpherePath();
      const markerCount = Math.max(2, activeLimit());
      const primeNumbers = firstPrimes(markerCount);
      const positions = [];
      const pointMeta = [];
      const primePoints = [];
      let heading = initialHeadingForRule(refs.rule.value);
      let position = new THREE.Vector3(0, 0, 0);
      let densityPosition = position.clone();
      let previousPrime = primeNumbers[0];
      let distance = 0;
      const activeEquation = refs.rule.value === "equation"
        ? parseCustomEquation(selectedEquationSource())
        : null;

      for (let index = 0; index < primeNumbers.length; index += 1) {
        const n = primeNumbers[index];
        const primeIndex = index + 1;
        const sum = digitSum(n);
        const primeGap = index === 0 ? 1 : Math.max(1, n - previousPrime);

        if (index > 0) {
          const step = stepLength(n, primeGap, refs.stepMode.value);
          let zDelta = zMovement(n, primeIndex, primeGap, sum, activeZMode());
          const move = heading.clone();
          if (move.lengthSq() < 0.0001) move.set(1, 0, 0);
          move.normalize();
          const next = position.clone().add(new THREE.Vector3(
            move.x * step,
            move.y * step,
            (move.z + zDelta) * step
          ));
          densityPosition = next.clone();
          applyForceFlatten(next);
          distance += next.distanceTo(position);
          position = next;
        }

        positions.push(position.clone());
        const meta = {
          n,
          index: positions.length - 1,
          primeIndex,
          z: position.z,
          densityX: densityPosition.x,
          densityY: densityPosition.y,
          densityZ: densityPosition.z,
          distance
        };
        pointMeta.push(meta);
        primePoints.push({ point: position.clone(), pointIndex: positions.length - 1, n, primeIndex, primeGap });

        heading = nextHeadingForPrime(heading, n, primeIndex, primeGap, sum, activeEquation);
        previousPrime = n;
      }

      return finalizePath(positions, pointMeta, primePoints);
    }

    function buildSpherePath() {
      const markerCount = Math.max(2, activeLimit());
      const primeNumbers = firstPrimes(markerCount);
      const positions = [];
      const pointMeta = [];
      const primePoints = [];
      const radius = activeSphereRadius();
      let heading = initialHeadingForRule(refs.rule.value);
      let spherePosition = sphereStartPosition(radius);
      let densityPosition = spherePosition.clone();
      let displayPosition = flattenedDisplayPoint(spherePosition);
      let previousPrime = primeNumbers[0];
      let distance = 0;
      const activeEquation = refs.rule.value === "equation"
        ? parseCustomEquation(selectedEquationSource())
        : null;

      for (let index = 0; index < primeNumbers.length; index += 1) {
        const n = primeNumbers[index];
        const primeIndex = index + 1;
        const sum = digitSum(n);
        const primeGap = index === 0 ? 1 : Math.max(1, n - previousPrime);

        if (index > 0) {
          const step = stepLength(n, primeGap, refs.stepMode.value);
          const zDelta = zMovement(n, primeIndex, primeGap, sum, activeZMode());
          const movement = heading.clone();
          if (movement.lengthSq() < 0.0001) movement.set(1, 0, 0);
          movement.z += zDelta;
          const tangent = tangentDirection(movement, spherePosition);
          const angle = step / radius;
          spherePosition = spherePosition.clone().multiplyScalar(Math.cos(angle))
            .add(tangent.multiplyScalar(radius * Math.sin(angle)));
          spherePosition.normalize().multiplyScalar(radius);
          densityPosition = spherePosition.clone();
          const nextDisplayPosition = flattenedDisplayPoint(spherePosition);
          distance += nextDisplayPosition.distanceTo(displayPosition);
          displayPosition = nextDisplayPosition;
          heading = tangentDirection(heading, spherePosition);
        }

        positions.push(displayPosition.clone());
        const meta = {
          n,
          index: positions.length - 1,
          primeIndex,
          z: displayPosition.z,
          densityX: densityPosition.x,
          densityY: densityPosition.y,
          densityZ: densityPosition.z,
          distance
        };
        pointMeta.push(meta);
        primePoints.push({ point: displayPosition.clone(), pointIndex: positions.length - 1, n, primeIndex, primeGap });

        heading = nextHeadingForPrime(heading, n, primeIndex, primeGap, sum, activeEquation);
        heading = tangentDirection(heading, spherePosition);
        previousPrime = n;
      }

      return finalizePath(positions, pointMeta, primePoints);
    }

    function finalizePath(positions, pointMeta, primePoints) {
      const box = new THREE.Box3().setFromPoints(positions);
      const center = box.getCenter(new THREE.Vector3());
      const pathLength = pointMeta.length ? pointMeta[pointMeta.length - 1].distance : 0;
      let maxDistance = 0;
      let minDensityX = Infinity;
      let minDensityY = Infinity;
      let minDensityZ = Infinity;
      let maxDensityX = -Infinity;
      let maxDensityY = -Infinity;
      let maxDensityZ = -Infinity;
      positions.forEach((point, index) => {
        const meta = pointMeta[index];
        meta.x = point.x;
        meta.y = point.y;
        meta.z = point.z;
        if (!Number.isFinite(meta.densityX)) meta.densityX = point.x;
        if (!Number.isFinite(meta.densityY)) meta.densityY = point.y;
        if (!Number.isFinite(meta.densityZ)) meta.densityZ = point.z;
        minDensityX = Math.min(minDensityX, meta.densityX);
        minDensityY = Math.min(minDensityY, meta.densityY);
        minDensityZ = Math.min(minDensityZ, meta.densityZ);
        maxDensityX = Math.max(maxDensityX, meta.densityX);
        maxDensityY = Math.max(maxDensityY, meta.densityY);
        maxDensityZ = Math.max(maxDensityZ, meta.densityZ);
        meta.pathDistance = meta.distance;
        meta.distance = point.distanceTo(center);
        maxDistance = Math.max(maxDistance, meta.distance);
      });
      const size = box.getSize(new THREE.Vector3());
      const maxDim = Math.max(size.x, size.y, size.z, 1);
      const densitySize = new THREE.Vector3(
        Math.max(0, maxDensityX - minDensityX),
        Math.max(0, maxDensityY - minDensityY),
        Math.max(0, maxDensityZ - minDensityZ)
      );
      const densityMaxDim = Math.max(densitySize.x, densitySize.y, densitySize.z, 1);
      const firstNumber = pointMeta.length ? pointMeta[0].n : 0;
      const lastNumber = pointMeta.length ? pointMeta[pointMeta.length - 1].n : firstNumber;
      return {
        positions,
        pointMeta,
        primePoints,
        bounds: {
          minZ: box.min.z,
          maxZ: box.max.z,
          maxDistance,
          center,
          size,
          maxDim,
          densityMin: new THREE.Vector3(minDensityX, minDensityY, minDensityZ),
          densitySize,
          densityMaxDim,
          maxLineDensity: 0,
          maxMarkerDensity: 0,
          numberSpan: Math.max(1, lastNumber - firstNumber),
          pathLength: Math.max(1, pathLength),
          cubeSize: Math.max(1, maxDim * 1.02)
        }
      };
    }

    function makeLineGeometry(positions, pointMeta, bounds, pointCount = positions.length) {
      if (refs.colorMode.value === "density") ensureDensityMetrics(currentPath);
      const coords = [];
      const colors = [];
      const count = Math.max(2, Math.min(pointCount, positions.length));
      for (let i = 0; i < count; i += 1) {
        const point = positions[i];
        coords.push(point.x, point.y, point.z);
        const color = colorForPoint(pointMeta[i], bounds, refs.colorMode.value, positions.length, "line");
        colors.push(color.r, color.g, color.b);
      }
      const geometry = new LineGeometry();
      geometry.setPositions(coords);
      geometry.setColors(colors);
      return geometry;
    }

    function setActiveLineVisiblePointCount(pointCount) {
      if (!activeLine || !currentPath) return;
      const clamped = Math.max(2, Math.min(currentPath.positions.length, Math.floor(pointCount)));
      const visibleSegments = Math.max(1, clamped - 1);
      if (state.renderedDrawCount === clamped && activeLine.geometry.instanceCount === visibleSegments) return;
      activeLine.geometry.instanceCount = visibleSegments;
      state.renderedDrawCount = clamped;
    }

    function lineRenderWidth() {
      const value = Number(refs.lineWidth.value);
      return (Number.isFinite(value) ? value : Number(RESET_SETTING_DEFAULTS.lineWidth)) * 2;
    }

    function markerRenderScale() {
      const value = Number(refs.markerSize.value);
      return (Number.isFinite(value) ? value : Number(RESET_SETTING_DEFAULTS.markerSize)) * 0.02;
    }

    function makeLineMaterial(opacity) {
      const material = new LineMaterial({
        linewidth: lineRenderWidth(),
        vertexColors: true,
        transparent: true,
        opacity
      });
      setLineMaterialResolution(material);
      return material;
    }

    function setLineMaterialResolution(material, targetWidth = null, targetHeight = null) {
      const width = Math.max(1, targetWidth || canvas.clientWidth || window.innerWidth || 1);
      const height = Math.max(1, targetHeight || canvas.clientHeight || window.innerHeight || 1);
      material.resolution.set(width, height);
    }

    function updateLineMaterialResolutions(targetWidth = null, targetHeight = null) {
      [fullLine, activeLine].forEach((line) => {
        if (line && line.material && line.material.resolution) {
          setLineMaterialResolution(line.material, targetWidth, targetHeight);
        }
      });
    }

    function updateLineWidths() {
      [fullLine, activeLine].forEach((line) => {
        if (line && line.material) {
          line.material.linewidth = lineRenderWidth();
          line.material.needsUpdate = true;
        }
      });
    }

    function rebuildLineGeometriesForVisuals() {
      if (!currentPath || !fullLine || !activeLine) return;
      const nextFullGeometry = makeLineGeometry(currentPath.positions, currentPath.pointMeta, currentPath.bounds);
      const nextActiveGeometry = makeLineGeometry(currentPath.positions, currentPath.pointMeta, currentPath.bounds);
      fullLine.geometry.dispose();
      activeLine.geometry.dispose();
      fullLine.geometry = nextFullGeometry;
      activeLine.geometry = nextActiveGeometry;
      fullLine.computeLineDistances();
      activeLine.computeLineDistances();
      state.renderedDrawCount = 0;
      setActiveLineVisiblePointCount(state.drawCursor);
    }

    function setPointMarkerScaleForRender(renderHeight, pixelRatio = 1) {
      markerPointScale.value = Math.max(1, pixelRatio * (renderHeight || 1));
      [markerMesh, fastMarkerMesh].forEach((mesh) => {
        if (mesh && mesh.userData.markerKind === "points" && mesh.material.uniforms) {
          mesh.material.uniforms.scale.value = markerPointScale.value;
        }
      });
    }

    function updatePointMarkerScale() {
      setPointMarkerScaleForRender(canvas.clientHeight || window.innerHeight || 1, renderer.getPixelRatio());
    }

    function makePointMarkerMaterial(pointDiameter) {
      return new THREE.ShaderMaterial({
        uniforms: {
          pointSize: { value: pointDiameter },
          scale: markerPointScale
        },
        vertexShader: `
          uniform float pointSize;
          uniform float scale;
          attribute vec3 color;
          varying vec3 vColor;
          void main() {
            vColor = color;
            vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
            gl_Position = projectionMatrix * mvPosition;
            gl_PointSize = max(1.0, pointSize * scale / max(1.0, -mvPosition.z));
          }
        `,
        fragmentShader: `
          varying vec3 vColor;
          void main() {
            float distanceFromCenter = distance(gl_PointCoord, vec2(0.5));
            if (distanceFromCenter > 0.5) discard;
            gl_FragColor = vec4(vColor, 1.0);
          }
        `
      });
    }

    function markerSourceIndices(sampleIndices = null) {
      if (sampleIndices) return sampleIndices;
      return currentPath.primePoints.map((_, index) => index);
    }

    function markerPointIndexForSource(sourceIndex) {
      return markerPointIndices[sourceIndex] || 0;
    }

    function makeMarkerObject(sampleIndices = null) {
      if (!currentPath || currentPath.primePoints.length === 0) return null;
      if (refs.markerColorMode.value === "density") ensureDensityMetrics(currentPath);
      const sourceIndices = markerSourceIndices(sampleIndices);
      const radius = Math.max(0.006, currentPath.bounds.maxDim * 0.006) * markerRenderScale();

      if (refs.perfPointMarkers.checked) {
        const positions = new Float32Array(sourceIndices.length * 3);
        const colors = new Float32Array(sourceIndices.length * 3);
        sourceIndices.forEach((sourceIndex, index) => {
          const marker = currentPath.primePoints[sourceIndex];
          const point = marker.point;
          const color = colorForPoint(
            currentPath.pointMeta[marker.pointIndex],
            currentPath.bounds,
            refs.markerColorMode.value,
            currentPath.positions.length,
            "marker"
          );
          positions[index * 3] = point.x;
          positions[index * 3 + 1] = point.y;
          positions[index * 3 + 2] = point.z;
          colors[index * 3] = color.r;
          colors[index * 3 + 1] = color.g;
          colors[index * 3 + 2] = color.b;
        });
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
        geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
        geometry.computeBoundingSphere();
        const points = new THREE.Points(geometry, makePointMarkerMaterial(radius * 2));
        points.userData.markerKind = "points";
        points.userData.sourceIndices = sourceIndices;
        points.userData.pointIndices = sourceIndices.map(markerPointIndexForSource);
        return points;
      }

      const geometry = new THREE.SphereGeometry(radius, 10, 8);
      const material = new THREE.MeshBasicMaterial({ vertexColors: true });
      const instancedMesh = new THREE.InstancedMesh(geometry, material, sourceIndices.length);
      const matrix = new THREE.Matrix4();
      const color = new THREE.Color();
      sourceIndices.forEach((sourceIndex, index) => {
        const marker = currentPath.primePoints[sourceIndex];
        matrix.makeTranslation(marker.point.x, marker.point.y, marker.point.z);
        instancedMesh.setMatrixAt(index, matrix);
        color.copy(colorForPoint(
          currentPath.pointMeta[marker.pointIndex],
          currentPath.bounds,
          refs.markerColorMode.value,
          currentPath.positions.length,
          "marker"
        ));
        instancedMesh.setColorAt(index, color);
      });
      instancedMesh.instanceMatrix.needsUpdate = true;
      instancedMesh.userData.markerKind = "instanced";
      instancedMesh.userData.sourceIndices = sourceIndices;
      instancedMesh.userData.pointIndices = sourceIndices.map(markerPointIndexForSource);
      return instancedMesh;
    }

    function makeFastMarkerSampleIndices(totalCount) {
      const maxSamples = Math.min(75000, totalCount);
      if (totalCount <= maxSamples) return null;
      const indices = [];
      const step = (totalCount - 1) / Math.max(1, maxSamples - 1);
      let previous = -1;
      for (let i = 0; i < maxSamples; i += 1) {
        const next = Math.min(totalCount - 1, Math.round(i * step));
        if (next !== previous) indices.push(next);
        previous = next;
      }
      return indices;
    }

    function rebuildMarkerMesh() {
      disposeObject(markerMesh);
      disposeObject(fastMarkerMesh);
      markerMesh = null;
      fastMarkerMesh = null;
      if (!currentPath || currentPath.primePoints.length === 0) return;
      updatePointMarkerScale();
      markerMesh = makeMarkerObject();
      scene.add(markerMesh);
      const fastSampleIndices = makeFastMarkerSampleIndices(currentPath.primePoints.length);
      if (fastSampleIndices) {
        fastMarkerMesh = makeMarkerObject(fastSampleIndices);
        fastMarkerMesh.visible = false;
        scene.add(fastMarkerMesh);
      }
      setDrawCount(state.drawCursor);
    }

    function rebuildEndpointMesh() {
      disposeObject(endpointMesh);
      endpointMesh = null;
      if (!currentPath || currentPath.positions.length < 2) return;
      const radius = Math.max(0.03, currentPath.bounds.maxDim * 0.012) * Number(refs.endpointSize.value);
      let geometryFactory = null;
      if (refs.endpointShape.value === "cube") {
        geometryFactory = () => new THREE.BoxGeometry(radius * 1.8, radius * 1.8, radius * 1.8);
      } else if (refs.endpointShape.value === "diamond") {
        geometryFactory = () => new THREE.OctahedronGeometry(radius * 1.25, 0);
      } else {
        geometryFactory = () => new THREE.SphereGeometry(radius, 14, 10);
      }
      const start = currentPath.positions[0];
      const end = currentPath.positions[currentPath.positions.length - 1];
      endpointMesh = new THREE.Group();
      const startMesh = new THREE.Mesh(
        geometryFactory(),
        new THREE.MeshBasicMaterial({ color: refs.endpointStartColor.value })
      );
      startMesh.position.copy(start);
      const firstPrime = currentPath.primePoints[0] || null;
      startMesh.userData.endpointInfo = {
        label: "Start",
        pointNumber: 0,
        prime: firstPrime ? firstPrime.n : null,
        markerIndex: firstPrime ? firstPrime.primeIndex : null
      };
      endpointMesh.add(startMesh);
      const endMesh = new THREE.Mesh(
        geometryFactory(),
        new THREE.MeshBasicMaterial({ color: refs.endpointEndColor.value })
      );
      endMesh.position.copy(end);
      const lastPrime = currentPath.primePoints[currentPath.primePoints.length - 1] || null;
      endMesh.userData.endpointInfo = {
        label: "End",
        pointNumber: currentPath.positions.length - 1,
        prime: lastPrime ? lastPrime.n : null,
        markerIndex: lastPrime ? lastPrime.primeIndex : null
      };
      endpointMesh.add(endMesh);
      endpointMesh.visible = refs.showEndpoints.checked;
      scene.add(endpointMesh);
    }

    function rebuildCubeHelpers() {
      disposeObject(cubeEdges);
      disposeObject(cubeSides);
      cubeEdges = null;
      cubeSides = null;
      if (!currentPath) return;
      const cubeSize = currentPath.bounds.cubeSize;
      const geometry = new THREE.BoxGeometry(cubeSize, cubeSize, cubeSize);
      const edgeGeometry = new THREE.EdgesGeometry(geometry);
      const edgeMaterial = new THREE.LineBasicMaterial({ color: 0xe6edf7, transparent: true, opacity: 0.62 });
      cubeEdges = new THREE.LineSegments(edgeGeometry, edgeMaterial);
      cubeEdges.position.copy(currentPath.bounds.center);
      cubeEdges.visible = refs.wrapCube.checked;
      scene.add(cubeEdges);

      const makeSideMaterial = (color) => new THREE.MeshBasicMaterial({
        color,
        transparent: true,
        opacity: 0.075,
        side: THREE.DoubleSide,
        depthWrite: false
      });
      const sideMaterials = [
        makeSideMaterial(0xff4f5f),
        makeSideMaterial(0xff4f5f),
        makeSideMaterial(0x66d98f),
        makeSideMaterial(0x66d98f),
        makeSideMaterial(0x5f9cff),
        makeSideMaterial(0x5f9cff)
      ];
      cubeSides = new THREE.Mesh(geometry, sideMaterials);
      cubeSides.position.copy(currentPath.bounds.center);
      cubeSides.visible = refs.wrapCube.checked && refs.tintCubeSides.checked;
      scene.add(cubeSides);
    }

    function rebuildSphereGuide() {
      disposeObject(sphereGuide);
      sphereGuide = null;
      if (!currentPath || !refs.mapToSphere.checked || !refs.showBoundingSphere.checked) return;
      const radius = activeSphereRadius();
      sphereGuide = new THREE.Mesh(
        new THREE.SphereGeometry(radius, 64, 32),
        new THREE.MeshBasicMaterial({
          color: refs.sphereColor.value,
          transparent: !refs.solidBoundingSphere.checked,
          opacity: refs.solidBoundingSphere.checked ? 1 : 0.11,
          depthWrite: refs.solidBoundingSphere.checked,
          side: THREE.DoubleSide
        })
      );
      sphereGuide.position.set(0, 0, 0);
      sphereGuide.visible = refs.mapToSphere.checked && refs.showBoundingSphere.checked;
      scene.add(sphereGuide);
    }

    function calculationSettingsSnapshot() {
      return {
        limitNumber: String(activeLimit()),
        memoryLimitGb: refs.memoryLimitGb.value,
        unlimitedMemory: refs.unlimitedMemory.checked,
        rule: refs.rule.value,
        useAxisTurnDegrees: refs.useAxisTurnDegrees.checked,
        turnDegree: refs.turnDegree.value,
        turnDegreeX: refs.turnDegreeX.value,
        turnDegreeY: refs.turnDegreeY.value,
        turnDegreeZ: refs.turnDegreeZ.value,
        equation: refs.equation.value,
      customAxisEquation: refs.customAxisEquation.value,
      customAngleEquation: refs.customAngleEquation.value,
        stepMode: refs.stepMode.value,
        zMode: refs.zMode.value,
        forceFlatten: refs.forceFlatten.value,
        mapToSphere: refs.mapToSphere.checked,
        sphereRadius: String(activeSphereRadius()),
        sphereStartAxis: refs.sphereStartAxis.value
      };
    }

    function sameCalculationSettings(a, b) {
      return Boolean(a && b) &&
        a.limitNumber === b.limitNumber &&
        a.memoryLimitGb === b.memoryLimitGb &&
        a.unlimitedMemory === b.unlimitedMemory &&
        a.rule === b.rule &&
        a.useAxisTurnDegrees === b.useAxisTurnDegrees &&
        a.turnDegree === b.turnDegree &&
        a.turnDegreeX === b.turnDegreeX &&
        a.turnDegreeY === b.turnDegreeY &&
        a.turnDegreeZ === b.turnDegreeZ &&
        a.equation === b.equation &&
        a.customAxisEquation === b.customAxisEquation &&
        a.customAngleEquation === b.customAngleEquation &&
        a.stepMode === b.stepMode &&
        a.zMode === b.zMode &&
        a.forceFlatten === b.forceFlatten &&
        a.mapToSphere === b.mapToSphere &&
        a.sphereRadius === b.sphereRadius &&
        a.sphereStartAxis === b.sphereStartAxis;
    }

    function syncPendingCalculationState() {
      state.calculationPending = !sameCalculationSettings(state.appliedPlaybackSettings, calculationSettingsSnapshot());
      refs.pendingCalculation.style.display = state.calculationPending ? "block" : "none";
    }

    function setCalculationControlsDisabled(disabled) {
      [
        refs.playButton,
        refs.calculateButton,
        refs.resetPathButton,
        refs.limit,
        refs.limitNumber,
        refs.memoryLimitGb,
        refs.unlimitedMemory,
        refs.rule,
        refs.useAxisTurnDegrees,
        refs.turnDegree,
        refs.turnDegreeX,
        refs.turnDegreeY,
        refs.turnDegreeZ,
        refs.realtimePathRules,
        refs.equation,
        refs.customAxisEquation,
        refs.customAngleEquation,
        refs.stepMode,
        refs.zMode,
        refs.forceFlatten,
        refs.mapToSphere,
        refs.sphereRadius,
        refs.sphereRadiusNumber,
        refs.sphereStartAxis,
        refs.showBoundingSphere
      ].forEach((control) => {
        control.disabled = disabled;
      });
      if (!disabled) {
        syncEquationControlState();
        syncManualTurnControlState();
        syncZMovementControlState();
        syncSphereMappingControlState();
      }
    }

    function setLoadingState(active) {
      state.calculating = active;
      refs.loadingOverlay.style.display = active ? "block" : "none";
      setCalculationControlsDisabled(active);
      refs.calculateButton.textContent = active ? "Calculating..." : "Calculate";
    }

    function nextFrame() {
      return new Promise((resolve) => window.requestAnimationFrame(resolve));
    }

    function applyDeferredCalculationControls() {
      normalizeLimitControls(true);
      normalizeSphereControls();
      syncEquationControlState();
      syncManualTurnControlState();
      syncZMovementControlState();
      syncSphereMappingControlState();
    }

    function updateScene() {
      const preserveView = Boolean(currentPath);
      const savedCameraPosition = camera.position.clone();
      const savedControlsTarget = controls.target.clone();

      disposeObject(fullLine);
      disposeObject(activeLine);
      disposeObject(markerMesh);
      disposeObject(fastMarkerMesh);
      disposeObject(endpointMesh);
      disposeObject(cubeEdges);
      disposeObject(cubeSides);
      disposeObject(sphereGuide);
      fullLine = null;
      activeLine = null;
      markerMesh = null;
      fastMarkerMesh = null;
      endpointMesh = null;
      cubeEdges = null;
      cubeSides = null;
      sphereGuide = null;
      markerPointIndices = [];
      markerPrimeNumbers = [];
      markerPrimeIndices = [];
      currentPath = null;
      state.renderedDrawCount = 0;

      const path = buildPath();
      currentPath = path;
      state.pathBounds = path.bounds;
      state.totalPoints = path.positions.length;
      state.drawCursor = state.totalPoints;
      state.playing = false;
      refs.playButton.textContent = "Play";
      configureSpeedRange();

      const fullGeometry = makeLineGeometry(path.positions, path.pointMeta, path.bounds);
      const activeGeometry = makeLineGeometry(path.positions, path.pointMeta, path.bounds);
      fullLine = new Line2(fullGeometry, makeLineMaterial(0.20));
      activeLine = new Line2(activeGeometry, makeLineMaterial(1));
      fullLine.computeLineDistances();
      activeLine.computeLineDistances();
      state.renderedDrawCount = state.totalPoints;
      scene.add(fullLine);
      scene.add(activeLine);

      if (path.primePoints.length > 0) {
        markerPointIndices = path.primePoints.map((marker) => marker.pointIndex);
        markerPrimeNumbers = path.primePoints.map((marker) => marker.n);
        markerPrimeIndices = path.primePoints.map((marker) => marker.primeIndex);
        rebuildMarkerMesh();
      }
      rebuildEndpointMesh();
      rebuildCubeHelpers();
      rebuildSphereGuide();

      updateHelpers(path.bounds);
      if (preserveView) {
        const target = gridCenterPoint(path.bounds);
        const viewSize = Math.max(path.bounds.maxDim, radiusFromCenter(path.bounds, target) * 2);
        state.baseDistance = Math.max(16, viewSize * 1.45);
        updateControlZoomBounds(state.baseDistance);
        camera.position.copy(savedCameraPosition);
        controls.target.copy(savedControlsTarget);
        updateCameraClipping(camera.position.distanceTo(controls.target));
        camera.updateProjectionMatrix();
        controls.update();
        syncZoomControlFromCamera();
      } else {
        resetView();
      }
      setDrawCount(state.totalPoints);
      updateRenderVisibility();
      updateStats(path);
      refreshBrowserMemoryReadout();
      state.appliedPlaybackSettings = calculationSettingsSnapshot();
      syncPendingCalculationState();
    }

    async function calculateScene({ startPlaybackAfter = false } = {}) {
      if (state.calculating) return;
      clearError();
      setLoadingState(true);
      state.playing = false;
      refs.playButton.textContent = "Play";
      try {
        applyDeferredCalculationControls();
        updateLabels();
        await nextFrame();
        await nextFrame();
        updateScene();
        if (startPlaybackAfter) {
          startPlayback();
        }
      } catch (error) {
        showError(error && error.message ? error.message : "Unable to calculate the path.");
      } finally {
        setLoadingState(false);
        syncPendingCalculationState();
      }
    }

    function scheduleRealtimePathCalculation() {
      if (!refs.realtimePathRules.checked) return;
      if (state.realtimeCalculationTimer) {
        window.clearTimeout(state.realtimeCalculationTimer);
      }
      state.realtimeCalculationTimer = window.setTimeout(async () => {
        state.realtimeCalculationTimer = null;
        if (!refs.realtimePathRules.checked) return;
        if (state.calculating) {
          scheduleRealtimePathCalculation();
          return;
        }
        if (state.calculationPending) {
          await calculateScene();
        }
      }, 120);
    }

    function syncGridHelperVisibility() {
      if (planes.xy) planes.xy.visible = refs.showXY.checked;
      if (planes.xz) planes.xz.visible = refs.showXZ.checked;
      if (planes.yz) planes.yz.visible = refs.showYZ.checked;
      if (axesHelper) axesHelper.visible = refs.showXY.checked || refs.showXZ.checked || refs.showYZ.checked;
    }

    function updateHelpers(bounds) {
      disposeObject(axesHelper);
      disposeObject(planes.xy);
      disposeObject(planes.xz);
      disposeObject(planes.yz);

      const center = gridCenterPoint(bounds);
      const squareSize = gridSquareWorldSize(bounds);
      const radius = radiusFromCenter(bounds, center);
      const coveredDiameter = Math.max(2, radius * 2 * 1.08);
      const divisions = squareSize
        ? Math.max(2, Math.ceil(coveredDiameter / squareSize))
        : 20;
      const size = squareSize
        ? Math.max(squareSize * divisions, squareSize * 2)
        : Math.max(20, Math.ceil(coveredDiameter));

      axesHelper = new THREE.AxesHelper(Math.max(6, size * 0.18));
      axesHelper.position.copy(center);
      scene.add(axesHelper);

      planes.xy = new THREE.GridHelper(size, divisions, 0x596170, 0x2d333d);
      planes.xz = new THREE.GridHelper(size, divisions, 0x66d98f, 0x284232);
      planes.yz = new THREE.GridHelper(size, divisions, 0xc47dff, 0x3b2d46);
      planes.xy.rotation.x = Math.PI / 2;
      planes.yz.rotation.z = Math.PI / 2;
      planes.xy.position.copy(center);
      planes.xz.position.copy(center);
      planes.yz.position.copy(center);
      syncGridHelperVisibility();
      scene.add(planes.xy);
      scene.add(planes.xz);
      scene.add(planes.yz);
    }

    function gridSquareDigitSpan() {
      const value = Number(refs.gridSquareSize.value);
      return Number.isFinite(value) && value > 0 ? value : null;
    }

    function gridSquareWorldSize(bounds) {
      const digitSpan = gridSquareDigitSpan();
      if (!digitSpan || !bounds) return null;
      const worldPerDigit = Math.max(1, bounds.pathLength || 1) / Math.max(1, bounds.numberSpan || 1);
      return Math.max(0.0001, digitSpan * worldPerDigit);
    }

    function gridCenterPoint(bounds = state.pathBounds) {
      if (!bounds || refs.gridCenterMode.value === "origin") return new THREE.Vector3(0, 0, 0);
      return bounds.center.clone();
    }

    function radiusFromCenter(bounds, center) {
      const half = bounds.size.clone().multiplyScalar(0.5);
      const offset = bounds.center.clone().sub(center);
      return Math.max(
        Math.abs(offset.x) + half.x,
        Math.abs(offset.y) + half.y,
        Math.abs(offset.z) + half.z,
        1
      );
    }

    function resetView() {
      const bounds = state.pathBounds;
      const target = gridCenterPoint(bounds);
      const viewSize = bounds ? Math.max(bounds.maxDim, radiusFromCenter(bounds, target) * 2) : 40;
      const base = Math.max(16, viewSize * 1.45);
      state.baseDistance = base;
      updateControlZoomBounds(base);
      const distance = base / Number(refs.zoom.value);
      controls.target.copy(target);
      const direction = new THREE.Vector3(1, 0.65, 1).normalize();
      camera.position.copy(controls.target).add(direction.multiplyScalar(distance));
      updateCameraClipping(distance);
      camera.updateProjectionMatrix();
      controls.update();
    }

    function applyZoom(preserveDirection = true) {
      const bounds = state.pathBounds;
      const target = gridCenterPoint(bounds);
      const viewSize = bounds ? Math.max(bounds.maxDim, radiusFromCenter(bounds, target) * 2) : 40;
      const base = Math.max(16, viewSize * 1.45);
      state.baseDistance = base;
      updateControlZoomBounds(base);
      const zoom = Number(refs.zoom.value);
      const distance = base / zoom;
      if (!preserveDirection || camera.position.lengthSq() < 0.001) {
        resetView();
        return;
      }
      const direction = camera.position.clone().sub(controls.target);
      if (direction.lengthSq() < 0.001) direction.set(1, 0.65, 1);
      direction.normalize();
      camera.position.copy(controls.target).add(direction.multiplyScalar(distance));
      updateCameraClipping(distance);
      camera.updateProjectionMatrix();
      controls.update();
    }

    function updateCameraClipping(distance) {
      const safeDistance = Math.max(1, Number.isFinite(distance) ? distance : state.baseDistance || 40);
      camera.near = Math.max(0.01, safeDistance / 1000);
      camera.far = Math.max(1000, safeDistance * 80);
    }

    function updateControlZoomBounds(base = state.baseDistance) {
      controls.minDistance = base / Number(refs.zoom.max);
      controls.maxDistance = base / Number(refs.zoom.min);
    }

    function syncZoomControlFromCamera() {
      if (!state.baseDistance) return;
      const distance = camera.position.distanceTo(controls.target);
      if (!Number.isFinite(distance) || distance <= 0) return;
      const min = Number(refs.zoom.min);
      const max = Number(refs.zoom.max);
      const step = Number(refs.zoom.step) || 0.05;
      const rawZoom = state.baseDistance / distance;
      const clamped = Math.max(min, Math.min(max, rawZoom));
      const snapped = Math.round(clamped / step) * step;
      refs.zoom.value = snapped.toFixed(2);
      updateLabels();
    }

    function updateStats(path) {
      const size = path.bounds.size;
      const firstPrime = path.primePoints[0] ? path.primePoints[0].n : 0;
      const lastPrime = path.primePoints.length ? path.primePoints[path.primePoints.length - 1].n : 0;
      state.statsBase =
        "markers=" + path.primePoints.length +
        " | prime range=" + formatCount(firstPrime) + ".." + formatCount(lastPrime) +
        " | bounds=" + size.x.toFixed(1) + " x " + size.y.toFixed(1) + " x " + size.z.toFixed(1) +
        " | rule=" + refs.rule.options[refs.rule.selectedIndex].text;
      refreshStatsText();
    }

    function refreshStatsText() {
      if (!state.statsBase) return;
      if (state.drawCursor < state.totalPoints) {
        const percent = Math.min(100, Math.max(0, state.drawCursor / Math.max(1, state.totalPoints) * 100));
        refs.stats.textContent = state.statsBase +
          " | drawing " + formatCount(state.drawCursor) + "/" + formatCount(state.totalPoints) +
          " (" + percent.toFixed(1) + "%)";
        return;
      }
      refs.stats.textContent = state.statsBase;
    }

    function selectedOptionText(control) {
      if (!control) return "";
      const option = control.options ? control.options[control.selectedIndex] : null;
      return option ? option.textContent : String(control.value || "");
    }

    function cleanScreenshotText(value) {
      return String(value || "").replace(/\s+/g, " ").trim();
    }

    function screenshotResolution() {
      const parts = String(refs.screenshotResolution.value || "2560x1440").split("x");
      const width = Math.max(1, Number(parts[0]) || 2560);
      const height = Math.max(1, Number(parts[1]) || 1440);
      return { width, height };
    }

    function screenshotMetadataLines() {
      const lines = [];
      if (refs.screenshotIncludeStats.checked) {
        const stats = cleanScreenshotText(refs.stats.textContent);
        if (stats) lines.push("Stats: " + stats);
      }
      if (refs.screenshotIncludeRule.checked) {
        const zLabel = ruleUsesZAxis(refs.rule.value)
          ? "disabled by rule"
          : selectedOptionText(refs.zMode);
        lines.push(
          "Rule: " + selectedOptionText(refs.rule) +
          " | step length=" + selectedOptionText(refs.stepMode) +
          " | z movement=" + zLabel +
          " | force flatten=" + selectedOptionText(refs.forceFlatten)
        );
        if (usesTurnDegree(refs.rule.value)) {
          const turnLabel = refs.useAxisTurnDegrees.checked
            ? "X=" + refs.turnDegreeX.value + " deg, Y=" + refs.turnDegreeY.value + " deg, Z=" + refs.turnDegreeZ.value + " deg"
            : refs.turnDegree.value + " deg";
          lines.push("Turn degree: " + turnLabel);
        }
        if (refs.rule.value === "equation") {
          lines.push("Equation preset: " + selectedOptionText(refs.equation));
          lines.push("Axis equation: [" + cleanScreenshotText(refs.customAxisEquation.value) + "]");
          lines.push("Angle equation: " + cleanScreenshotText(refs.customAngleEquation.value));
        }
      }
      if (refs.screenshotIncludeSphere.checked) {
        if (!refs.mapToSphere.checked) {
          lines.push("Sphere mapping: off");
        } else {
          lines.push(
            "Sphere mapping: on | radius=" + formatCount(activeSphereRadius()) +
            " | start axis=" + selectedOptionText(refs.sphereStartAxis)
          );
          lines.push(
            "Sphere guide: " + (refs.showBoundingSphere.checked ? "shown" : "hidden") +
            " | solid color=" + (refs.solidBoundingSphere.checked ? refs.sphereColor.value : "off") +
            " | force flatten=" + selectedOptionText(refs.forceFlatten)
          );
        }
      }
      return lines;
    }

    function splitLongScreenshotToken(ctx, token, maxWidth) {
      const pieces = [];
      let current = "";
      Array.from(token).forEach((char) => {
        const next = current + char;
        if (current && ctx.measureText(next).width > maxWidth) {
          pieces.push(current);
          current = char;
        } else {
          current = next;
        }
      });
      if (current) pieces.push(current);
      return pieces;
    }

    function wrapScreenshotLines(ctx, lines, maxWidth) {
      const wrapped = [];
      lines.forEach((line) => {
        const words = String(line).split(/\s+/).filter(Boolean);
        let current = "";
        words.forEach((word) => {
          const pieces = ctx.measureText(word).width > maxWidth
            ? splitLongScreenshotToken(ctx, word, maxWidth)
            : [word];
          pieces.forEach((piece) => {
            const next = current ? current + " " + piece : piece;
            if (current && ctx.measureText(next).width > maxWidth) {
              wrapped.push(current);
              current = piece;
            } else {
              current = next;
            }
          });
        });
        if (current) wrapped.push(current);
      });
      return wrapped;
    }

    function createScreenshotRenderer(renderCanvas) {
      const screenshotRenderer = new THREE.WebGLRenderer({
        canvas: renderCanvas,
        antialias: true,
        preserveDrawingBuffer: true
      });
      screenshotRenderer.setPixelRatio(1);
      screenshotRenderer.setClearColor(0x101114, 1);
      return screenshotRenderer;
    }

    function renderScreenshotScene(width, height, renderTarget = {}) {
      updateRenderVisibility();
      controls.update();
      const renderCanvas = renderTarget.canvas || document.createElement("canvas");
      let screenshotRenderer = renderTarget.renderer || null;
      const ownsRenderer = !screenshotRenderer;
      try {
        if (!screenshotRenderer) {
          screenshotRenderer = createScreenshotRenderer(renderCanvas);
        }
        screenshotRenderer.setSize(width, height, false);

        updateLineMaterialResolutions(width, height);
        setPointMarkerScaleForRender(height, 1);

        const screenshotCamera = camera.clone();
        screenshotCamera.aspect = width / Math.max(height, 1);
        screenshotCamera.updateProjectionMatrix();
        screenshotRenderer.render(scene, screenshotCamera);
      } finally {
        updateLineMaterialResolutions();
        setPointMarkerScaleForRender(canvas.clientHeight || window.innerHeight || 1, renderer.getPixelRatio());
        if (screenshotRenderer && ownsRenderer) screenshotRenderer.dispose();
      }
      return renderCanvas;
    }

    function composeScreenshotCanvas(renderCanvas, metadataLines, placement) {
      const width = renderCanvas.width;
      const height = renderCanvas.height;
      const fontSize = Math.max(24, Math.round(width / 98.5));
      const lineHeight = Math.round(fontSize * 1.45);
      const padding = Math.round(fontSize * 1.55);
      const font = fontSize + "px \"Segoe UI\", system-ui, -apple-system, BlinkMacSystemFont, sans-serif";
      const measureCanvas = document.createElement("canvas");
      const measureContext = measureCanvas.getContext("2d");
      measureContext.font = font;
      const outputCanvas = document.createElement("canvas");
      const outputContext = outputCanvas.getContext("2d");

      function prepareScreenshotTextContext() {
        outputContext.font = font;
        outputContext.textBaseline = "top";
      }

      if (!metadataLines.length) {
        outputCanvas.width = width;
        outputCanvas.height = height;
        outputContext.drawImage(renderCanvas, 0, 0);
        return outputCanvas;
      }

      if (placement === "overlay") {
        const panelWidth = Math.min(width - padding * 2, Math.max(width * 0.44, Math.min(1180, width - padding * 2)));
        const wrapped = wrapScreenshotLines(measureContext, metadataLines, panelWidth - padding * 2);
        const panelHeight = Math.min(height - padding * 2, padding * 2 + wrapped.length * lineHeight);
        const panelX = padding;
        const panelY = Math.max(padding, height - panelHeight - padding);
        outputCanvas.width = width;
        outputCanvas.height = height;
        prepareScreenshotTextContext();
        outputContext.drawImage(renderCanvas, 0, 0);
        outputContext.fillStyle = "rgba(15, 17, 21, 0.82)";
        outputContext.fillRect(panelX, panelY, panelWidth, panelHeight);
        outputContext.strokeStyle = "rgba(255, 255, 255, 0.20)";
        outputContext.strokeRect(panelX + 0.5, panelY + 0.5, panelWidth - 1, panelHeight - 1);
        outputContext.fillStyle = "#d4d8df";
        wrapped.slice(0, Math.floor((panelHeight - padding * 2) / lineHeight)).forEach((line, index) => {
          outputContext.fillText(line, panelX + padding, panelY + padding + index * lineHeight);
        });
        return outputCanvas;
      }

      const wrapped = wrapScreenshotLines(measureContext, metadataLines, width - padding * 2);
      const infoHeight = padding * 2 + wrapped.length * lineHeight;
      outputCanvas.width = width;
      outputCanvas.height = height + infoHeight;
      prepareScreenshotTextContext();
      outputContext.drawImage(renderCanvas, 0, 0);
      outputContext.fillStyle = "#101114";
      outputContext.fillRect(0, height, width, infoHeight);
      outputContext.strokeStyle = "rgba(255, 255, 255, 0.16)";
      outputContext.beginPath();
      outputContext.moveTo(0, height + 0.5);
      outputContext.lineTo(width, height + 0.5);
      outputContext.stroke();
      outputContext.fillStyle = "#d4d8df";
      wrapped.forEach((line, index) => {
        outputContext.fillText(line, padding, height + padding + index * lineHeight);
      });
      return outputCanvas;
    }

    function canvasToPngBlob(sourceCanvas) {
      return new Promise((resolve) => {
        sourceCanvas.toBlob((blob) => resolve(blob), "image/png");
      });
    }

    function asciiBytes(text) {
      const bytes = new Uint8Array(text.length);
      for (let index = 0; index < text.length; index += 1) {
        bytes[index] = text.charCodeAt(index) & 0xff;
      }
      return bytes;
    }

    class GifByteWriter {
      constructor() {
        this.parts = [];
      }

      byte(value) {
        this.parts.push(Uint8Array.of(value & 0xff));
      }

      bytes(values) {
        this.parts.push(values instanceof Uint8Array ? values : Uint8Array.from(values));
      }

      ascii(text) {
        this.bytes(asciiBytes(text));
      }

      u16(value) {
        this.bytes([value & 0xff, (value >> 8) & 0xff]);
      }

      subBlocks(bytes) {
        for (let offset = 0; offset < bytes.length; offset += 255) {
          const chunk = bytes.subarray(offset, Math.min(bytes.length, offset + 255));
          this.byte(chunk.length);
          this.bytes(chunk);
        }
        this.byte(0);
      }

      blob(type) {
        return new Blob(this.parts, { type });
      }
    }

    function gifPalette332() {
      const redGreenLevels = [0, 18, 54, 91, 128, 166, 210, 255];
      const blueLevels = [0, 42, 128, 255];
      const palette = new Uint8Array(256 * 3);
      for (let index = 0; index < 256; index += 1) {
        const red = (index >> 5) & 7;
        const green = (index >> 2) & 7;
        const blue = index & 3;
        palette[index * 3] = redGreenLevels[red];
        palette[index * 3 + 1] = redGreenLevels[green];
        palette[index * 3 + 2] = blueLevels[blue];
      }
      return palette;
    }

    function canvasToGifPaletteIndices(sourceCanvas) {
      const context = sourceCanvas.getContext("2d", { willReadFrequently: true });
      const image = context.getImageData(0, 0, sourceCanvas.width, sourceCanvas.height);
      const data = image.data;
      const indices = new Uint8Array(sourceCanvas.width * sourceCanvas.height);
      for (let source = 0, target = 0; source < data.length; source += 4, target += 1) {
        const alpha = data[source + 3];
        if (alpha < 128) {
          indices[target] = 0;
        } else {
          const red = Math.round(data[source] * 7 / 255);
          const green = Math.round(data[source + 1] * 7 / 255);
          const blue = Math.round(data[source + 2] * 3 / 255);
          indices[target] = (red << 5) | (green << 2) | blue;
        }
      }
      return indices;
    }

    function lzwEncodeGifIndices(indices, minCodeSize = 8) {
      const clearCode = 1 << minCodeSize;
      const endCode = clearCode + 1;
      let nextCode = endCode + 1;
      let codeSize = minCodeSize + 1;
      let maxCode = (1 << codeSize) - 1;
      let bitBuffer = 0;
      let bitCount = 0;
      const output = [];
      let dictionary = new Map();

      function writeCode(code) {
        bitBuffer |= code << bitCount;
        bitCount += codeSize;
        while (bitCount >= 8) {
          output.push(bitBuffer & 0xff);
          bitBuffer >>= 8;
          bitCount -= 8;
        }
        if (nextCode > maxCode && codeSize < 12) {
          codeSize += 1;
          maxCode = (1 << codeSize) - 1;
        }
      }

      function resetDictionary() {
        dictionary = new Map();
        nextCode = endCode + 1;
        codeSize = minCodeSize + 1;
        maxCode = (1 << codeSize) - 1;
      }

      if (!indices.length) return new Uint8Array();
      writeCode(clearCode);
      let prefix = indices[0];
      for (let index = 1; index < indices.length; index += 1) {
        const value = indices[index];
        const key = prefix + "," + value;
        const knownCode = dictionary.get(key);
        if (knownCode !== undefined) {
          prefix = knownCode;
          continue;
        }

        writeCode(prefix);
        if (nextCode < 4096) {
          dictionary.set(key, nextCode);
          nextCode += 1;
        } else {
          writeCode(clearCode);
          resetDictionary();
        }
        prefix = value;
      }
      writeCode(prefix);
      writeCode(endCode);
      if (bitCount > 0) output.push(bitBuffer & 0xff);
      return Uint8Array.from(output);
    }

    class GifEncoder {
      constructor(width, height, delayCs) {
        this.width = width;
        this.height = height;
        this.delayCs = Math.max(1, Math.round(delayCs));
        this.writer = new GifByteWriter();
        this.closed = false;
        this.writer.ascii("GIF89a");
        this.writer.u16(width);
        this.writer.u16(height);
        this.writer.byte(0xf7);
        this.writer.byte(0);
        this.writer.byte(0);
        this.writer.bytes(gifPalette332());
        this.writer.bytes([0x21, 0xff, 0x0b]);
        this.writer.ascii("NETSCAPE2.0");
        this.writer.bytes([0x03, 0x01, 0x00, 0x00, 0x00]);
      }

      addFrame(frameCanvas) {
        if (this.closed) throw new Error("GIF encoder is already closed.");
        if (frameCanvas.width !== this.width || frameCanvas.height !== this.height) {
          throw new Error("GIF frame dimensions changed during recording.");
        }
        const indices = canvasToGifPaletteIndices(frameCanvas);
        const compressed = lzwEncodeGifIndices(indices, 8);
        this.writer.bytes([0x21, 0xf9, 0x04, 0x00]);
        this.writer.u16(this.delayCs);
        this.writer.bytes([0x00, 0x00, 0x2c]);
        this.writer.u16(0);
        this.writer.u16(0);
        this.writer.u16(this.width);
        this.writer.u16(this.height);
        this.writer.byte(0x00);
        this.writer.byte(8);
        this.writer.subBlocks(compressed);
      }

      finish() {
        if (!this.closed) {
          this.writer.byte(0x3b);
          this.closed = true;
        }
        return this.writer.blob("image/gif");
      }
    }

    function screenshotFilename() {
      const timestamp = new Date().toISOString().replace(/[:.]/g, "-");
      return "prime-playground-" + refs.screenshotResolution.value + "-" + timestamp + ".png";
    }

    function gifFilename() {
      const timestamp = new Date().toISOString().replace(/[:.]/g, "-");
      return "prime-playground-" + refs.screenshotResolution.value + "-" + timestamp + ".gif";
    }

    function downloadBlob(blob, filename) {
      const link = document.createElement("a");
      const url = URL.createObjectURL(blob);
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    async function captureScreenshot() {
      if (state.calculating || state.recordingGif) {
        flashButton(refs.screenshotButton, "Busy");
        return;
      }
      const originalText = refs.screenshotButton.textContent;
      refs.screenshotButton.disabled = true;
      refs.screenshotButton.textContent = "Capturing...";
      try {
        const { width, height } = screenshotResolution();
        const renderCanvas = renderScreenshotScene(width, height);
        const outputCanvas = composeScreenshotCanvas(
          renderCanvas,
          screenshotMetadataLines(),
          refs.screenshotInfoPlacement.value
        );
        const blob = await canvasToPngBlob(outputCanvas);
        if (!blob) throw new Error("Browser did not create a PNG blob.");
        downloadBlob(blob, screenshotFilename());
        refs.screenshotButton.textContent = originalText;
        flashButton(refs.screenshotButton, "Captured");
      } catch (error) {
        refs.screenshotButton.textContent = originalText;
        showError(error && error.message ? error.message : "Unable to capture screenshot.");
      } finally {
        refs.screenshotButton.disabled = false;
      }
    }

    function setGifRecordingControls(active) {
      refs.recordGifButton.disabled = active;
      refs.screenshotButton.disabled = active;
      refs.playButton.disabled = active;
      refs.resetPathButton.disabled = active;
      refs.calculateButton.disabled = active;
    }

    function makeGifFrame(width, height, metadataLines, placement, renderTarget) {
      const sphereMaterial = sphereGuide && sphereGuide.material && !refs.solidBoundingSphere.checked
        ? sphereGuide.material
        : null;
      const previousOpacity = sphereMaterial ? sphereMaterial.opacity : null;
      if (sphereMaterial) {
        sphereMaterial.opacity = Math.min(previousOpacity, 0.03);
      }
      try {
        const renderCanvas = renderScreenshotScene(width, height, renderTarget);
        return composeScreenshotCanvas(renderCanvas, metadataLines, placement);
      } finally {
        if (sphereMaterial) sphereMaterial.opacity = previousOpacity;
      }
    }

    async function recordGif() {
      if (state.calculating || state.recordingGif) {
        flashButton(refs.recordGifButton, "Busy");
        return;
      }
      clearError();
      const originalText = refs.recordGifButton.textContent;
      let gifRenderer = null;
      try {
        if (state.calculationPending) {
          refs.recordGifButton.textContent = "Calculating...";
          await calculateScene();
        }
        if (!activeLine || !currentPath || state.totalPoints < 2) {
          throw new Error("Calculate a path before recording a GIF.");
        }

        state.recordingGif = true;
        setGifRecordingControls(true);
        refs.recordGifButton.textContent = "Recording...";

        const { width, height } = screenshotResolution();
        const frameRate = 12;
        const frameInterval = 1000 / frameRate;
        const delayCs = 100 / frameRate;
        const metadataLines = screenshotMetadataLines();
        const placement = refs.screenshotInfoPlacement.value;
        const renderCanvas = document.createElement("canvas");
        gifRenderer = createScreenshotRenderer(renderCanvas);
        const renderTarget = { canvas: renderCanvas, renderer: gifRenderer };
        let encoder = null;
        let frameCount = 0;

        function captureGifFrame() {
          const frameCanvas = makeGifFrame(width, height, metadataLines, placement, renderTarget);
          if (!encoder) {
            encoder = new GifEncoder(frameCanvas.width, frameCanvas.height, delayCs);
          }
          encoder.addFrame(frameCanvas);
          frameCount += 1;
          refs.recordGifButton.textContent = "Recording " + formatCount(frameCount);
        }

        setDrawCount(2);
        startPlayback();
        captureGifFrame();
        let lastFrameTime = performance.now();
        while (state.playing || state.drawCursor < state.totalPoints) {
          await nextFrame();
          const now = performance.now();
          const finished = state.drawCursor >= state.totalPoints;
          if (finished || now - lastFrameTime >= frameInterval) {
            captureGifFrame();
            lastFrameTime = now;
            await nextFrame();
          }
        }

        if (!encoder) throw new Error("No GIF frames were recorded.");
        refs.recordGifButton.textContent = "Encoding...";
        await nextFrame();
        downloadBlob(encoder.finish(), gifFilename());
        refs.recordGifButton.textContent = originalText;
        flashButton(refs.recordGifButton, "Recorded");
      } catch (error) {
        refs.recordGifButton.textContent = originalText;
        showError(error && error.message ? error.message : "Unable to record GIF.");
      } finally {
        if (gifRenderer) gifRenderer.dispose();
        state.recordingGif = false;
        state.playing = false;
        refs.playButton.textContent = "Play";
        setGifRecordingControls(false);
        updateRenderVisibility();
      }
    }

    function markerCountForPointCount(pointCount) {
      let low = 0;
      let high = markerPointIndices.length;
      while (low < high) {
        const mid = Math.floor((low + high) / 2);
        if (markerPointIndices[mid] < pointCount) {
          low = mid + 1;
        } else {
          high = mid;
        }
      }
      return low;
    }

    function sampledMarkerCountForPointCount(markerObject, pointCount) {
      if (!markerObject || !markerObject.userData.pointIndices) return 0;
      const pointIndices = markerObject.userData.pointIndices;
      let low = 0;
      let high = pointIndices.length;
      while (low < high) {
        const mid = Math.floor((low + high) / 2);
        if (pointIndices[mid] < pointCount) {
          low = mid + 1;
        } else {
          high = mid;
        }
      }
      return low;
    }

    function setMarkerObjectDrawCount(markerObject, renderedCount) {
      if (!markerObject) return;
      const count = sampledMarkerCountForPointCount(markerObject, renderedCount);
      if (markerObject.userData.markerKind === "points") {
        markerObject.geometry.setDrawRange(0, count);
      } else {
        markerObject.count = count;
      }
    }

    function markerObjectDrawCount(markerObject) {
      if (!markerObject) return 0;
      if (markerObject.userData.markerKind === "points") {
        const total = markerObject.geometry.attributes.position
          ? markerObject.geometry.attributes.position.count
          : 0;
        const rangeCount = markerObject.geometry.drawRange.count;
        return Math.min(total, Number.isFinite(rangeCount) ? rangeCount : total);
      }
      return markerObject.count || 0;
    }

    function activeMarkerObject() {
      if (fastMarkerMesh && fastMarkerMesh.visible) return fastMarkerMesh;
      if (markerMesh && markerMesh.visible) return markerMesh;
      return null;
    }

    function updatePlaybackPrimeLabel() {
      const partialPlayback = state.playing || state.drawCursor < state.totalPoints;
      if (!partialPlayback) {
        refs.playbackPrime.style.display = "none";
        refs.playbackPrime.textContent = "";
        return;
      }
      const processedMarkers = markerCountForPointCount(state.drawCursor);
      const totalMarkers = markerPrimeNumbers.length;
      if (processedMarkers > 0) {
        const prime = markerPrimeNumbers[processedMarkers - 1];
        refs.playbackPrime.textContent =
          "Prime being processed: " + formatCount(prime) +
          " | marker " + formatCount(processedMarkers) + "/" + formatCount(totalMarkers);
      } else {
        refs.playbackPrime.textContent =
          "Prime being processed: waiting for 2 | marker 0/" + formatCount(totalMarkers);
      }
      refs.playbackPrime.style.display = "block";
    }

    function updateRenderVisibility() {
      const linesVisible = refs.showLines.checked;
      const partialPlayback = state.playing || state.drawCursor < state.totalPoints;
      if (fullLine) fullLine.visible = linesVisible && !partialPlayback;
      if (activeLine) activeLine.visible = linesVisible;
      const markerVisible = refs.showMarkers.checked;
      const fastMarkersActive = markerVisible && refs.perfFastOrbit.checked && state.orbiting && fastMarkerMesh;
      if (markerMesh) {
        markerMesh.visible = markerVisible && !fastMarkersActive;
      }
      if (fastMarkerMesh) {
        fastMarkerMesh.visible = Boolean(fastMarkersActive);
      }
      if (endpointMesh) endpointMesh.visible = refs.showEndpoints.checked;
      if (!refs.showMarkerHover.checked ||
          (!activeMarkerObject() && (!endpointMesh || !endpointMesh.visible))) {
        hideMarkerTooltip();
      }
      if (cubeEdges) cubeEdges.visible = refs.wrapCube.checked;
      if (cubeSides) cubeSides.visible = refs.wrapCube.checked && refs.tintCubeSides.checked;
      if (sphereGuide) sphereGuide.visible = refs.mapToSphere.checked && refs.showBoundingSphere.checked;
      updatePlaybackPrimeLabel();
    }

    function syncEquationControlState() {
      const equationEnabled = refs.rule.value === "equation";
      refs.equationGroup.hidden = !equationEnabled;
      refs.equation.disabled = !equationEnabled;
      refs.equation.title = equationEnabled ? "" : "Set Prime turn rule to Equation preset to use this.";
      refs.equationSourceGroup.hidden = !equationEnabled;
      refs.customAxisEquation.disabled = !equationEnabled;
      refs.customAngleEquation.disabled = !equationEnabled;
      refs.customAxisEquation.title = equationEnabled
        ? "Editing here changes this calculation only. Selecting another preset reloads that preset's original equation."
        : "Set Prime turn rule to Equation preset to use this.";
      refs.customAngleEquation.title = refs.customAxisEquation.title;
      updateCustomEquationStatus();
    }

    function syncManualTurnControlState() {
      const turnEnabled = usesTurnDegree(refs.rule.value);
      const perAxisAvailable = turnEnabled && refs.rule.value !== "prime90";
      if (!perAxisAvailable) refs.useAxisTurnDegrees.checked = false;
      const perAxisEnabled = perAxisAvailable && refs.useAxisTurnDegrees.checked;
      refs.forceFlattenGroup.hidden = ruleIsFlat(refs.rule.value) && !refs.mapToSphere.checked;
      refs.turnDegreeGroup.hidden = !turnEnabled || perAxisEnabled;
      refs.useAxisTurnDegreesGroup.hidden = !perAxisAvailable;
      refs.turnDegree.disabled = !turnEnabled || perAxisEnabled;
      refs.turnDegree.title = turnEnabled ? "" : "This rule computes its own turn angle.";
      refs.useAxisTurnDegrees.disabled = !perAxisAvailable;
      refs.useAxisTurnDegrees.title = perAxisAvailable ? "" : "This rule does not use per-axis turn degrees.";
      refs.axisTurnDegreeGroup.classList.toggle("visible", perAxisEnabled);
      [refs.turnDegreeX, refs.turnDegreeY, refs.turnDegreeZ].forEach((control) => {
        control.disabled = !perAxisEnabled;
        control.title = control.disabled ? "Enable per-axis turn degrees for an angle-based rule." : "";
      });
    }

    function syncZMovementControlState() {
      const zDisabled = ruleUsesZAxis(refs.rule.value);
      refs.zModeGroup.hidden = zDisabled;
      refs.zMode.disabled = zDisabled;
      refs.zMode.title = zDisabled ? "Disabled because this prime turn rule already uses the Z axis." : "";
    }

    function syncSphereMappingControlState() {
      const enabled = refs.mapToSphere.checked;
      const solidColorEnabled = enabled && refs.forceFlatten.value === "none";
      refs.sphereOptions.hidden = !enabled;
      [refs.sphereRadius, refs.sphereRadiusNumber, refs.sphereStartAxis, refs.showBoundingSphere].forEach((control) => {
        control.disabled = !enabled;
        control.title = enabled ? "" : "Enable Map to sphere to use this.";
      });
      refs.solidBoundingSphere.disabled = !solidColorEnabled;
      refs.solidBoundingSphere.title = !enabled
        ? "Enable Map to sphere to use this."
        : solidColorEnabled
          ? ""
          : "Disabled while flattened.";
      const sphereColorEnabled = solidColorEnabled && refs.solidBoundingSphere.checked;
      refs.sphereColorGroup.hidden = !sphereColorEnabled;
      refs.sphereColor.disabled = !sphereColorEnabled;
      if (sphereGuide) sphereGuide.visible = enabled && refs.showBoundingSphere.checked;
    }

    function ensureVisiblePlaybackLayer(changedControl) {
      if (!refs.showLines.checked && !refs.showMarkers.checked) {
        if (changedControl === refs.showLines) {
          refs.showMarkers.checked = true;
        } else {
          refs.showLines.checked = true;
        }
      }
    }

    function hideMarkerTooltip() {
      refs.markerTooltip.style.display = "none";
      refs.markerTooltip.textContent = "";
    }

    function showHoverTooltip(text, event, rect) {
      refs.markerTooltip.textContent = text;
      refs.markerTooltip.style.left = Math.round(event.clientX - rect.left) + "px";
      refs.markerTooltip.style.top = Math.round(event.clientY - rect.top) + "px";
      refs.markerTooltip.style.display = "block";
    }

    function updateMarkerHover(event) {
      const activeMarkers = activeMarkerObject();
      const markersAvailable = activeMarkers && markerObjectDrawCount(activeMarkers) > 0;
      const endpointsAvailable = endpointMesh && endpointMesh.visible && endpointMesh.children.length > 0;
      if (!refs.showMarkerHover.checked || (!markersAvailable && !endpointsAvailable)) {
        hideMarkerTooltip();
        return;
      }
      const rect = canvas.getBoundingClientRect();
      pointer.x = ((event.clientX - rect.left) / Math.max(rect.width, 1)) * 2 - 1;
      pointer.y = -(((event.clientY - rect.top) / Math.max(rect.height, 1)) * 2 - 1);
      raycaster.setFromCamera(pointer, camera);

      if (endpointsAvailable) {
        const endpointHits = raycaster.intersectObjects(endpointMesh.children, false);
        const endpointHit = endpointHits.find((entry) => entry.object.userData.endpointInfo);
        if (endpointHit) {
          const info = endpointHit.object.userData.endpointInfo;
          const primeText = info.prime === null
            ? "no prime marker"
            : "Prime " + formatCount(info.prime) + " | marker " + formatCount(info.markerIndex);
          showHoverTooltip(
            info.label + " | " + primeText,
            event,
            rect
          );
          return;
        }
      }

      if (markersAvailable) {
        const intersections = raycaster.intersectObject(activeMarkers, false);
        const hit = intersections.find((entry) => {
          const localIndex = entry.instanceId !== undefined ? entry.instanceId : entry.index;
          return localIndex !== undefined && localIndex < markerObjectDrawCount(activeMarkers);
        });
        if (hit) {
          const localIndex = hit.instanceId !== undefined ? hit.instanceId : hit.index;
          const sourceIndex = activeMarkers.userData.sourceIndices[localIndex] || 0;
          const prime = markerPrimeNumbers[sourceIndex];
          const primeIndex = markerPrimeIndices[sourceIndex];
          showHoverTooltip("Prime " + formatCount(prime) + " | marker " + formatCount(primeIndex), event, rect);
          return;
        }
      }
      hideMarkerTooltip();
    }

    function setDrawCount(count) {
      const numericCount = Number(count);
      const clamped = Math.max(2, Math.min(state.totalPoints, Number.isFinite(numericCount) ? numericCount : 2));
      const renderedCount = Math.floor(clamped);
      state.drawCursor = clamped;
      if (activeLine) {
        setActiveLineVisiblePointCount(renderedCount);
      }
      if (markerMesh) {
        setMarkerObjectDrawCount(markerMesh, renderedCount);
      }
      if (fastMarkerMesh) {
        setMarkerObjectDrawCount(fastMarkerMesh, renderedCount);
      }
      updateRenderVisibility();
      refreshStatsText();
    }

    function updateLabels({ syncSpeedNumber = true } = {}) {
      refs.speedValue.textContent = isInstantSpeed() ? "Instant" : formatCount(Number(refs.speed.value));
      refs.speedUnit.textContent = isInstantSpeed() ? "" : " seg/s";
      if (isInstantSpeed() && syncSpeedNumber) {
        refs.speedNumber.value = "";
        refs.speedNumber.placeholder = "Instant";
        refs.speedNumber.title = "Move the speed slider left from Instant to type an exact speed.";
        refs.speedNumber.disabled = true;
      } else if (!isInstantSpeed()) {
        refs.speedNumber.disabled = false;
        refs.speedNumber.placeholder = "";
        refs.speedNumber.title = "";
        if (syncSpeedNumber) {
          refs.speedNumber.value = String(Math.round(Number(refs.speed.value)));
        }
      }
      refs.zoomValue.textContent = Number(refs.zoom.value).toFixed(2);
      refs.limitValue.textContent = formatCount(activeLimit());
      refs.turnDegreeValue.textContent = refs.turnDegree.value;
      refs.turnDegreeXValue.textContent = refs.turnDegreeX.value;
      refs.turnDegreeYValue.textContent = refs.turnDegreeY.value;
      refs.turnDegreeZValue.textContent = refs.turnDegreeZ.value;
      refs.sphereRadiusValue.textContent = formatCount(activeSphereRadius());
      refs.lineWidthValue.textContent = Number(refs.lineWidth.value).toFixed(3);
      refs.markerSizeValue.textContent = Number(refs.markerSize.value).toFixed(3);
      refs.endpointSizeValue.textContent = Number(refs.endpointSize.value).toFixed(2);
      refreshBrowserMemoryReadout();
    }

    function speedStepForTotal(totalPoints) {
      return 1;
    }

    function configureSpeedRange() {
      const wasInstant = isInstantSpeed();
      const previousValue = Number(refs.speed.value);
      const baseFiniteMax = Math.max(1, state.totalPoints - 1);
      const step = speedStepForTotal(state.totalPoints);
      const min = 1;
      const snappedFiniteMax = min + Math.ceil(Math.max(0, baseFiniteMax - min) / step) * step;
      const instantValue = snappedFiniteMax + step;
      refs.speed.min = String(min);
      refs.speed.step = String(step);
      refs.speed.max = String(instantValue);
      refs.speed.dataset.finiteMax = String(snappedFiniteMax);
      refs.speedNumber.min = String(min);
      refs.speedNumber.step = "1";
      refs.speedNumber.max = String(snappedFiniteMax);
      if (wasInstant) {
        refs.speed.value = refs.speed.max;
      } else {
        refs.speed.value = String(Math.max(min, Math.min(previousValue, snappedFiniteMax)));
      }
      updateLabels();
    }

    function normalizeSpeedNumberInput() {
      const parsed = Number(refs.speedNumber.value);
      const min = Number(refs.speed.min) || 1;
      const max = Number(refs.speed.dataset.finiteMax || refs.speed.max) || min;
      if (!Number.isFinite(parsed)) {
        refs.speedNumber.value = String(Math.round(Math.min(Math.max(Number(refs.speed.value) || min, min), max)));
        return;
      }
      const clamped = Math.round(Math.min(Math.max(parsed, min), max));
      refs.speed.value = String(clamped);
      refs.speedNumber.value = String(clamped);
      updateLabels();
    }

    function isInstantSpeed() {
      return Number(refs.speed.value) >= Number(refs.speed.max);
    }

    function playbackStep(delta) {
      return isInstantSpeed() ? state.totalPoints : state.drawCursor + delta * Number(refs.speed.value);
    }

    function startPlayback() {
      if (!activeLine) return;
      if (state.drawCursor >= state.totalPoints) {
        setDrawCount(2);
      }
      state.playing = true;
      refs.playButton.textContent = "Pause";
      updateRenderVisibility();
    }

    function resetPathPlayback() {
      if (!currentPath || state.totalPoints < 2) return;
      state.playing = false;
      refs.playButton.textContent = "Play";
      setDrawCount(2);
      updateRenderVisibility();
    }

    async function togglePlay() {
      if (state.calculating || state.recordingGif) return;
      if (state.playing) {
        state.playing = false;
        refs.playButton.textContent = "Play";
        updateRenderVisibility();
        return;
      }
      if (state.calculationPending) {
        await calculateScene({ startPlaybackAfter: true });
        return;
      }
      startPlayback();
    }

    function resize() {
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      if (canvas.width !== Math.floor(width * renderer.getPixelRatio()) ||
          canvas.height !== Math.floor(height * renderer.getPixelRatio())) {
        renderer.setSize(width, height, false);
        camera.aspect = width / Math.max(height, 1);
        camera.updateProjectionMatrix();
        updateLineMaterialResolutions();
        updatePointMarkerScale();
      }
    }

    function beginFastOrbit() {
      if (!refs.perfFastOrbit.checked || !fastMarkerMesh) return;
      if (state.orbitIdleTimer) {
        window.clearTimeout(state.orbitIdleTimer);
        state.orbitIdleTimer = null;
      }
      state.orbiting = true;
      updateRenderVisibility();
    }

    function endFastOrbitSoon() {
      if (state.orbitIdleTimer) window.clearTimeout(state.orbitIdleTimer);
      state.orbitIdleTimer = window.setTimeout(() => {
        state.orbiting = false;
        state.orbitIdleTimer = null;
        updateRenderVisibility();
      }, 220);
    }

    function handleControlChange() {
      if (state.orbiting) endFastOrbitSoon();
      syncZoomControlFromCamera();
    }

    function attachControlEvents() {
      controls.addEventListener("start", beginFastOrbit);
      controls.addEventListener("end", endFastOrbitSoon);
      controls.addEventListener("change", handleControlChange);
    }

    function attachCanvasEvents() {
      canvas.addEventListener("pointermove", updateMarkerHover);
      canvas.addEventListener("pointerleave", hideMarkerTooltip);
    }

    function rebuildRendererForPerformance() {
      const lean = refs.perfLeanRenderer.checked;
      if (renderer.userData && renderer.userData.lean === lean) {
        renderer.setPixelRatio(lean ? 1 : Math.min(window.devicePixelRatio || 1, 2));
        resize();
        return;
      }

      const previousCanvas = canvas;
      const nextCanvas = previousCanvas.cloneNode(false);
      previousCanvas.replaceWith(nextCanvas);
      canvas = nextCanvas;

      try {
        controls.dispose();
      } catch (error) {
        console.warn("Unable to dispose old controls", error);
      }
      try {
        renderer.dispose();
        renderer.forceContextLoss();
      } catch (error) {
        console.warn("Unable to dispose old renderer", error);
      }

      renderer = createRenderer(lean);
      controls = createControls();
      attachControlEvents();
      attachCanvasEvents();
      resize();
      updateLineMaterialResolutions();
      updatePointMarkerScale();
    }

    function animate() {
      requestAnimationFrame(animate);
      const delta = clock.getDelta();
      if (state.playing) {
        setDrawCount(playbackStep(delta));
        if (state.drawCursor >= state.totalPoints) {
          state.playing = false;
          refs.playButton.textContent = "Play";
          updateRenderVisibility();
        }
      }
      controls.update();
      resize();
      renderer.render(scene, camera);
    }

    attachControlEvents();
    attachCanvasEvents();

    refs.playButton.addEventListener("click", togglePlay);
    refs.calculateButton.addEventListener("click", () => calculateScene());
    refs.resetPathButton.addEventListener("click", resetPathPlayback);
    refs.resetButton.addEventListener("click", resetView);
    refs.speed.addEventListener("input", () => {
      updateLabels();
    });
    refs.speedNumber.addEventListener("input", () => {
      const parsed = Number(refs.speedNumber.value);
      if (!Number.isFinite(parsed)) return;
      const min = Number(refs.speed.min) || 1;
      const max = Number(refs.speed.dataset.finiteMax || refs.speed.max) || min;
      refs.speed.value = String(Math.round(Math.min(Math.max(parsed, min), max)));
      updateLabels({ syncSpeedNumber: false });
    });
    refs.speedNumber.addEventListener("change", normalizeSpeedNumberInput);
    refs.zoom.addEventListener("input", () => {
      updateLabels();
      applyZoom(true);
    });
    refs.limit.addEventListener("input", () => {
      refs.limitNumber.value = refs.limit.value;
      updateLabels();
      syncPendingCalculationState();
    });
    refs.limit.addEventListener("change", () => {
      refs.limitNumber.value = refs.limit.value;
      normalizeLimitControls(true);
      syncPendingCalculationState();
    });
    refs.limitNumber.addEventListener("input", () => {
      updateLabels();
      syncPendingCalculationState();
    });
    refs.limitNumber.addEventListener("change", () => {
      normalizeLimitControls(true);
      syncPendingCalculationState();
    });
    refs.memoryLimitGb.addEventListener("change", () => {
      normalizeLimitControls(true);
      syncPendingCalculationState();
    });
    refs.unlimitedMemory.addEventListener("change", () => {
      normalizeLimitControls(!refs.unlimitedMemory.checked);
      syncPendingCalculationState();
    });

    refs.rule.addEventListener("input", () => {
      syncEquationControlState();
      syncManualTurnControlState();
      syncZMovementControlState();
      updateLabels();
      syncPendingCalculationState();
      scheduleRealtimePathCalculation();
    });

    refs.turnDegree.addEventListener("input", () => {
      turnRadians();
      updateLabels();
      syncPendingCalculationState();
      scheduleRealtimePathCalculation();
    });
    refs.useAxisTurnDegrees.addEventListener("change", () => {
      syncManualTurnControlState();
      syncPendingCalculationState();
      scheduleRealtimePathCalculation();
    });
    [refs.turnDegreeX, refs.turnDegreeY, refs.turnDegreeZ].forEach((control) => {
      control.addEventListener("input", () => {
        turnDegreesFromControl(control);
        updateLabels();
        syncPendingCalculationState();
        scheduleRealtimePathCalculation();
      });
    });

    refs.realtimePathRules.addEventListener("change", () => {
      if (refs.realtimePathRules.checked) scheduleRealtimePathCalculation();
    });

    [
      refs.equation,
      refs.stepMode,
      refs.zMode,
      refs.forceFlatten,
      refs.sphereRadius,
      refs.sphereRadiusNumber,
      refs.sphereStartAxis
    ].forEach((control) => {
      control.addEventListener("input", () => {
        if (control === refs.equation) {
          setEquationSourceFromSelectedPreset();
          syncEquationControlState();
        }
        if (control === refs.sphereRadius) {
          refs.sphereRadiusNumber.value = refs.sphereRadius.value;
          normalizeSphereControls();
        }
        if (control === refs.sphereRadiusNumber) {
          normalizeSphereControls();
        }
        if (control === refs.forceFlatten) {
          syncSphereMappingControlState();
        }
        updateLabels();
        syncPendingCalculationState();
        scheduleRealtimePathCalculation();
      });
    });

    refs.mapToSphere.addEventListener("change", () => {
      syncManualTurnControlState();
      syncSphereMappingControlState();
      updateLabels();
      syncPendingCalculationState();
      scheduleRealtimePathCalculation();
    });

    refs.showBoundingSphere.addEventListener("change", () => {
      if (refs.showBoundingSphere.checked) {
        rebuildSphereGuide();
      } else {
        disposeObject(sphereGuide);
        sphereGuide = null;
      }
      updateRenderVisibility();
    });

    refs.solidBoundingSphere.addEventListener("change", () => {
      syncSphereMappingControlState();
      if (sphereGuide) rebuildSphereGuide();
    });

    refs.sphereColor.addEventListener("input", () => {
      if (sphereGuide) rebuildSphereGuide();
    });

    [refs.customAxisEquation, refs.customAngleEquation].forEach((control) => control.addEventListener("input", () => {
      updateCustomEquationStatus();
      syncPendingCalculationState();
    }));
    [refs.customAxisEquation, refs.customAngleEquation].forEach((control) => control.addEventListener("blur", () => {
      scheduleRealtimePathCalculation();
    }));

    refs.colorMode.addEventListener("input", () => {
      updateLabels();
      rebuildLineGeometriesForVisuals();
      updateRenderVisibility();
    });
    refs.markerColorMode.addEventListener("input", () => {
      rebuildMarkerMesh();
      updateRenderVisibility();
    });
    refs.lineWidth.addEventListener("input", () => {
      updateLabels();
      updateLineWidths();
    });
    refs.markerSize.addEventListener("input", () => {
      updateLabels();
      rebuildMarkerMesh();
      updateRenderVisibility();
    });
    refs.endpointShape.addEventListener("input", () => {
      rebuildEndpointMesh();
      updateRenderVisibility();
    });
    refs.endpointSize.addEventListener("input", () => {
      updateLabels();
      rebuildEndpointMesh();
      updateRenderVisibility();
    });
    [refs.endpointStartColor, refs.endpointEndColor].forEach((control) => {
      control.addEventListener("input", () => {
        rebuildEndpointMesh();
        updateRenderVisibility();
      });
    });

    [refs.showXY, refs.showXZ, refs.showYZ].forEach((control) => {
      control.addEventListener("change", () => {
        syncGridHelperVisibility();
        updateRenderVisibility();
      });
    });

    [refs.gridSquareSize, refs.gridCenterMode].forEach((control) => {
      control.addEventListener("input", () => {
        if (state.pathBounds) {
          updateHelpers(state.pathBounds);
          resetView();
        }
      });
    });

    [refs.showLines, refs.showMarkers].forEach((control) => {
      control.addEventListener("change", () => {
        ensureVisiblePlaybackLayer(control);
        setDrawCount(state.drawCursor);
        syncPendingCalculationState();
      });
    });

    refs.showMarkerHover.addEventListener("change", () => {
      if (!refs.showMarkerHover.checked) hideMarkerTooltip();
    });

    refs.showEndpoints.addEventListener("change", () => {
      updateRenderVisibility();
    });
    refs.wrapCube.addEventListener("change", () => {
      updateRenderVisibility();
    });
    refs.tintCubeSides.addEventListener("change", () => {
      updateRenderVisibility();
    });

    refs.perfPointMarkers.addEventListener("change", () => {
      rebuildMarkerMesh();
      updateRenderVisibility();
    });
    refs.perfFastOrbit.addEventListener("change", () => {
      if (!refs.perfFastOrbit.checked) {
        state.orbiting = false;
        if (state.orbitIdleTimer) {
          window.clearTimeout(state.orbitIdleTimer);
          state.orbitIdleTimer = null;
        }
      }
      updateRenderVisibility();
    });
    refs.perfLeanRenderer.addEventListener("change", () => {
      rebuildRendererForPerformance();
    });
    refs.screenshotButton.addEventListener("click", captureScreenshot);
    refs.recordGifButton.addEventListener("click", recordGif);

    refs.saveSettingsButton.addEventListener("click", () => {
      if (saveCurrentSettings()) flashButton(refs.saveSettingsButton, "Saved");
    });
    refs.clearSettingsButton.addEventListener("click", () => {
      storageRemove(SETTINGS_KEY);
      flashButton(refs.clearSettingsButton, "Cleared");
    });
    refs.savePresetButton.addEventListener("click", savePreset);
    refs.loadPresetButton.addEventListener("click", loadPreset);
    refs.deletePresetButton.addEventListener("click", deletePreset);
    refs.presetSelect.addEventListener("change", () => {
      if (refs.presetSelect.value) refs.presetName.value = refs.presetSelect.value;
    });
    document.querySelectorAll(".help-trigger").forEach((button) => {
      button.addEventListener("click", () => openHelp(button.dataset.help, button));
    });
    refs.closeHelp.addEventListener("click", closeHelp);
    refs.helpPopup.addEventListener("keydown", trapHelpDialogFocus);
    window.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && helpDialogIsOpen()) {
        event.preventDefault();
        closeHelp();
      }
    });

    async function startViewer() {
      await hydratePortableStorage();
      if (GENERATED_MAX_LIMIT < 2) {
      showError("The configured marker count is too small. Use 2 or greater.");
      } else {
      updatePresetSelect();
      const savedSettings = storageGet(SETTINGS_KEY, null);
      applySettings(savedSettings);
      normalizeLimitControls(true);
      normalizeSphereControls();
      syncEquationControlState();
      syncManualTurnControlState();
      syncZMovementControlState();
      syncSphereMappingControlState();
      ensureVisiblePlaybackLayer(null);
      rebuildRendererForPerformance();
      state.appliedPlaybackSettings = null;
      syncPendingCalculationState();
      refs.stats.textContent = "Ready. Click Calculate to build the path.";
      refreshBrowserMemoryReadout();
      resetView();
      animate();
      }
    }

    startViewer();
  </script>
</body>
</html>
"""
)


def count_from_memory() -> int:
    return max(2, int(DEFAULT_MAX_MEMORY_GB * 1024 * 1024 * 1024 // ESTIMATED_BROWSER_BYTES_PER_MARKER))


def build_html() -> str:
    return HTML_TEMPLATE.substitute(
        default_limit=DEFAULT_LIMIT,
        max_limit=count_from_memory(),
        min_limit=min(10, DEFAULT_LIMIT),
        max_memory_gb=f"{DEFAULT_MAX_MEMORY_GB:.2f}",
        bytes_per_marker=ESTIMATED_BROWSER_BYTES_PER_MARKER,
        unlimited_checked="",
        generated_at=html.escape(DEFAULT_GENERATED_AT, quote=True),
    )


def validate_settings_value(value):
    if not isinstance(value, dict) or isinstance(value, list):
        raise StorageValidationError("invalid storage payload")
    validated = {}
    for key, setting_value in value.items():
        if not isinstance(key, str) or key not in STORAGE_SETTING_IDS | LEGACY_STORAGE_SETTING_IDS:
            raise StorageValidationError("invalid storage payload")
        if key in LEGACY_STORAGE_SETTING_IDS:
            continue
        if isinstance(setting_value, bool):
            validated[key] = setting_value
        elif isinstance(setting_value, str):
            if len(setting_value.encode("utf-8")) > MAX_STORAGE_STRING_BYTES:
                raise StorageValidationError("invalid storage payload")
            validated[key] = setting_value
        else:
            raise StorageValidationError("invalid storage payload")
    return validated


def validate_presets_value(value):
    if not isinstance(value, dict) or isinstance(value, list):
        raise StorageValidationError("invalid storage payload")
    if len(value) > MAX_PRESET_COUNT:
        raise StorageValidationError("invalid storage payload")
    validated = {}
    for name, settings in value.items():
        if (
            not isinstance(name, str)
            or not name
            or name != name.strip()
            or len(name) > MAX_PRESET_NAME_LENGTH
        ):
            raise StorageValidationError("invalid storage payload")
        validated[name] = validate_settings_value(settings)
    return validated


def validate_storage_value(key: str, value):
    if value is None:
        return None
    if key == SETTINGS_STORAGE_KEY:
        return validate_settings_value(value)
    if key == PRESETS_STORAGE_KEY:
        return validate_presets_value(value)
    raise StorageValidationError("invalid storage payload")


def validate_storage_update(request):
    if not isinstance(request, dict) or isinstance(request, list):
        raise StorageValidationError("invalid storage payload")
    key = request.get("key")
    if not isinstance(key, str) or key not in ALLOWED_STORAGE_KEYS or "value" not in request:
        raise StorageValidationError("invalid storage payload")
    return key, validate_storage_value(key, request["value"])


def validate_storage_file_payload(payload):
    if not isinstance(payload, dict) or isinstance(payload, list):
        raise StorageValidationError("invalid storage payload")
    validated = {}
    for key, value in payload.items():
        if not isinstance(key, str) or key not in ALLOWED_STORAGE_KEYS:
            raise StorageValidationError("invalid storage payload")
        if value is None:
            raise StorageValidationError("invalid storage payload")
        validated[key] = validate_storage_value(key, value)
    return validated


def read_storage_file(storage_path: Path):
    try:
        if not storage_path.exists() or storage_path.stat().st_size > MAX_STORAGE_FILE_BYTES:
            return {}
        payload = json.loads(storage_path.read_text(encoding="utf-8"))
        return validate_storage_file_payload(payload)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, StorageValidationError):
        return {}


def encode_storage_payload(payload) -> str:
    body = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if len(body.encode("utf-8")) > MAX_STORAGE_FILE_BYTES:
        raise StorageValidationError("invalid storage payload")
    return body


def write_storage_file(storage_path: Path, payload) -> None:
    body = encode_storage_payload(payload)
    storage_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=storage_path.parent,
            prefix=f".{storage_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
            temp_file.write(body)
            temp_file.flush()
            os.fsync(temp_file.fileno())
        os.replace(temp_path, storage_path)
    finally:
        if temp_path and temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass


def build_static_allowlist(server_root: Path, output_name: str) -> set[str]:
    allowed_paths = {f"/{output_name}"}
    vendor_root = server_root / "vendor" / "three"
    if vendor_root.exists():
        for path in vendor_root.rglob("*.js"):
            if path.is_file():
                allowed_paths.add(f"/{path.relative_to(server_root).as_posix()}")
    return allowed_paths


def make_viewer_handler(server_root: Path, output_name: str, storage_path: Path, storage_token: str):
    """Build the request handler used by the local-only viewer server."""
    allowed_static_paths = build_static_allowlist(server_root, output_name)

    class ViewerHandler(SimpleHTTPRequestHandler):
        def __init__(self, *handler_args, **handler_kwargs):
            super().__init__(*handler_args, directory=str(server_root), **handler_kwargs)

        def log_message(self, format, *args):
            return

        def _request_path(self) -> str:
            return unquote(urlsplit(self.path).path)

        def end_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("X-Frame-Options", "DENY")
            super().end_headers()

        def _send_plain(self, status: int, body: str) -> None:
            encoded = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def _send_json(self, status: int, payload) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _host_is_allowed(self) -> bool:
            host = self.headers.get("Host")
            expected = f"127.0.0.1:{self.server.server_address[1]}"
            return host == expected

        def _token_is_allowed(self) -> bool:
            token = self.headers.get("X-Prime-Storage-Token", "")
            return secrets.compare_digest(token, storage_token)

        def _guard_host(self) -> bool:
            if self._host_is_allowed():
                return True
            self._send_plain(403, "Forbidden.")
            return False

        def _guard_storage_token(self) -> bool:
            if self._token_is_allowed():
                return True
            self._send_plain(403, "Forbidden.")
            return False

        def _read_storage_update(self):
            content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                raise StorageValidationError("invalid storage payload")
            try:
                content_length = int(self.headers.get("Content-Length", ""))
            except ValueError as error:
                raise StorageValidationError("invalid storage payload") from error
            if content_length < 1 or content_length > MAX_STORAGE_REQUEST_BYTES:
                raise StorageValidationError("invalid storage payload")
            body = self.rfile.read(content_length)
            if len(body) != content_length:
                raise StorageValidationError("invalid storage payload")
            try:
                request = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise StorageValidationError("invalid storage payload") from error
            return validate_storage_update(request)

        def do_GET(self):
            if not self._guard_host():
                return
            request_path = self._request_path()
            if request_path == STORAGE_ROUTE:
                if not self._guard_storage_token():
                    return
                self._send_json(200, read_storage_file(storage_path))
                return
            if request_path not in allowed_static_paths:
                self.send_error(404)
                return
            super().do_GET()

        def do_HEAD(self):
            if not self._guard_host():
                return
            request_path = self._request_path()
            if request_path == STORAGE_ROUTE:
                if not self._guard_storage_token():
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", "2")
                self.end_headers()
                return
            if request_path not in allowed_static_paths:
                self.send_error(404)
                return
            super().do_HEAD()

        def do_PUT(self):
            if not self._guard_host():
                return
            if self._request_path() != STORAGE_ROUTE:
                self.send_error(404)
                return
            if not self._guard_storage_token():
                return
            try:
                key, value = self._read_storage_update()
                payload = read_storage_file(storage_path)
                if value is None:
                    payload.pop(key, None)
                else:
                    payload[key] = value
                write_storage_file(storage_path, payload)
            except (OSError, StorageValidationError):
                self._send_plain(400, "Bad request.")
                return
            self.send_response(204)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

    return ViewerHandler


def serve_viewer(output: Path) -> None:
    """Serve the generated viewer and its local runtime dependencies over HTTP."""
    server_root = output.parent
    storage_path = server_root / ".prime_playground_storage.json"
    storage_token = secrets.token_urlsafe(32)
    ViewerHandler = make_viewer_handler(server_root, output.name, storage_path, storage_token)
    server = ThreadingHTTPServer(("127.0.0.1", 0), ViewerHandler)
    url = f"http://127.0.0.1:{server.server_address[1]}/{quote(output.name)}#storageToken={storage_token}"
    print(f"Serving {server_root} at {url}", flush=True)
    print("Press Ctrl+C or close this window to stop the local server.", flush=True)
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping local server.", flush=True)
    finally:
        server.server_close()


def main() -> int:
    if len(sys.argv) > 1:
        print("prime_playground.py does not accept startup parameters. Run: python prime_playground.py", file=sys.stderr)
        return 2
    html = build_html()
    output = Path("prime_playground.html").resolve()
    output.write_text(html, encoding="utf-8")
    print(f"Wrote {output}")
    print(f"Initial marker count: {DEFAULT_LIMIT:,}; cap: {count_from_memory():,} markers; browser memory budget: {DEFAULT_MAX_MEMORY_GB:.2f} GiB at ~{ESTIMATED_BROWSER_BYTES_PER_MARKER:,} bytes/marker.")
    print("Path compute: browser JavaScript; renderer: browser WebGL GPU.")
    serve_viewer(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
