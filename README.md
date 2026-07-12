# Prime Playground

Prime Playground is a Python-generated interactive 3D visualization tool for creating prime-number point-cloud paths.

## Screenshots

![Prime Playground GIF recording](screenshots/prime-playground-recording-1.gif)

![Prime Playground main window](screenshots/00_MainWindow.png)

![Prime Playground screenshot 1](screenshots/prime-playground-screenshot-1.png)

![Prime Playground screenshot 2](screenshots/prime-playground-screenshot-2.png)

![Prime Playground screenshot 3](screenshots/prime-playground-screenshot-3.png)

![Prime Playground screenshot 4](screenshots/prime-playground-screenshot-4.png)

![Prime Playground screenshot 5](screenshots/prime-playground-screenshot-5.png)

## Files

- `prime_playground.py`: source generator and main place to make changes.
- `prime_playground.html`: generated browser viewer.
- `Prime Playground.bat`: one-click Windows launcher.
- `LICENSE`: MIT license for the Prime Playground project.
- `vendor/three/`: offline Three.js 0.166.1 runtime and addon modules.

## Run

Generate the viewer, start the local server, and open it:

```powershell
python prime_playground.py
```

For the offline one-click Windows launch path, double-click `Prime Playground.bat`. It regenerates the viewer, starts a loopback-only local HTTP server, and opens the viewer in the default browser. Python 3.11 or newer must be installed as `python` or available through `py -3`. The launcher window owns the local server; press Ctrl+C or close that window to stop it.

The local server is intentional: modern browsers may block ES-module imports when the viewer is opened directly as a `file://` URL.

`prime_playground.py` does not accept startup parameters. Runtime controls such as marker count, memory budget, path rules, and presets are handled inside the browser UI.

Path calculation runs in browser JavaScript. The generated viewer renders through GPU-accelerated WebGL.

Generated output is deterministic by default: the committed viewer uses `Generated reproducible build.` in its metadata.

## Development Checks

Before committing changes to the generator, run:

```powershell
python -m py_compile prime_playground.py
```

To verify the browser viewer, run `python prime_playground.py`, confirm the local viewer opens, then stop the server with Ctrl+C.

## Prime Path Rules, Step Length, and Equations

The viewer builds the path one prime at a time. In the current generator, each displayed point is a prime marker, so `n` means the current prime number, `primeIndex` means this prime's 1-based position in the prime list, `primeGap` means the distance from the previous prime, and `sum` means the digit sum of `n`.

For each prime after the first, the viewer first chooses a step length, follows the current heading, optionally adds Additional Z movement, and then places the next point. After placing that point, the selected Prime turn rule changes the heading that will be used by the next step.

In simplified code, the movement part is:

```js
step = stepLength(n, primeGap, stepMode);
move = heading;
move = normalize(move);
next = position + [move.x * step, move.y * step, (move.z + zDelta) * step];
```

That order matters because the turn rule does not directly place the current point. It changes the direction for the next point, while Step length decides how far the current movement travels.

### Prime Turn Rules

The `Realtime` checkbox at the top of Path Rules is off by default. When enabled, changes to Path Rules controls automatically run a recalculation after a short debounce, so rule, turn-degree, equation, step-length, Z-movement, and force-flatten edits update the path without pressing Calculate.

- `Prime Z turn [Flat]` rotates the heading around the Z axis by the selected Turn degree after every prime. This usually makes a flat X/Y point cloud because rotating around Z keeps the path in the horizontal plane. It becomes 3D only if another enabled control adds height.

- `Prime gap angle [Flat]` also rotates around the Z axis, but the angle comes from the prime gap instead of the Turn degree slider. The equation is `angle = ((primeGap % 12) + 1) * Math.PI / 12`, so each gap becomes one of twelve 15-degree steps from 15 degrees through 180 degrees. This is usually flat because every turn stays around the same Z axis.

- `Prime gap angle X/Y/Z [3D]` uses the same prime-gap angle equation, `angle = ((primeGap % 12) + 1) * Math.PI / 12`, but it changes the turn axis with `axis = ["x", "y", "z"][(primeIndex - 1) % 3]`. That means the first prime-gap turn uses X, the next uses Y, the next uses Z, and then the cycle repeats. This is likely to make a 3D point cloud because X and Y rotations can tilt the heading out of the flat X/Y plane while Z rotations keep adding horizontal turns.

- `Prime modulo X/Y/Z turn [3D]` chooses the turn axis from the prime value: `n % 3 === 0` uses X, `n % 3 === 1` uses Y, and `n % 3 === 2` uses Z. Because the current path only places prime points, the X case is rare after prime 3 because larger primes are not divisible by 3. The angle comes from Turn degree, or from the matching per-axis turn degree when per-axis controls are enabled, and this rule is likely to make a 3D point cloud because X and Y rotations can tilt the heading out of the flat X/Y plane.

- `Prime Z/X/Y cycle [3D]` points the heading toward Z, then X, then Y, repeating for each prime. The target axis also flips sign every full cycle, so later cycles use negative directions and fold the path back through space. This rule is designed to produce a 3D point cloud.

- `Equation preset` computes both a changing turn axis and a changing turn angle from the current prime. This is usually the most 3D option because most equation axes include X, Y, and Z components, and because Additional Z movement remains available for this rule. The exact equation depends on the selected Equation preset.

### Step Length

Step length controls how far the path travels when it places the next prime point. It changes the spacing between points, but it does not choose the direction by itself.

- `Constant` uses `step = 1`. Every prime-to-prime move travels the same distance after the movement direction is normalized. This makes rule shapes easier to compare because distance is not changing with gaps or digit sums.

- `Prime gap scaled` uses `step = 0.7 + Math.min(primeGap, 30) * 0.12` for prime points. Larger prime gaps make longer steps, with the gap contribution capped at 30 so rare large gaps do not dominate the whole view. This can make clusters and stretched bridges because quiet prime regions produce longer jumps.

- `Digit sum scaled` uses `step = 0.55 + digitSum(n) * 0.08`. Primes with larger digit sums move farther than primes with smaller digit sums. This gives the path a repeating decimal-number rhythm because digit sums rise and reset as numbers grow.

- `Logarithmic` uses `step = 0.35 + Math.log(n + 1) * 0.32`. Steps grow slowly as prime values get larger. This keeps early points compact while gradually expanding the point cloud without sudden jumps.

### Additional Z Movement

Additional Z movement adds height to the current step after the heading direction is chosen. It is disabled for Prime turn rules that already use the Z axis, so it mainly matters for rules that do not claim Z directly, especially Equation preset.

- `None` uses `zDelta = 0`. The path can still become 3D if the heading already has a Z component. This option simply avoids adding a separate vertical wave.

- `Prime gaps` uses `zDelta = Math.min(primeGap, 30) * 0.12` for primes. Bigger prime gaps lift the path more, again capped at 30. This tends to create stepped height changes that match the same gap information used by Prime gap scaled step length.

- `Digit sum wave` uses `zDelta = ((sum % 9) - 4) * 0.055`. The digit sum creates small positive and negative vertical offsets. This can make a flat-looking rule ripple without fully changing its turn behavior.

- `Modulo wave` uses `zDelta = Math.sin(n * 0.42) * 0.16`. The height follows a smooth sine wave based on the prime value. This adds regular vertical motion even when gaps and digit sums are not changing much.

- `Equation height` uses `zDelta = Math.cos((primeIndex + 1) * 0.7) * 0.42` for primes. This makes height depend on where the prime appears in the prime list rather than on the prime value itself. It pairs naturally with Equation preset because both use prime index as part of the shape.

### Force Flatten

Force flatten projects the calculated point cloud onto a fixed plane after each step. It does not change the selected turn rule or equation; the heading can still rotate in 3D, but the stored point is flattened before it is added to the path.

- `None` keeps the full calculated 3D path.
- `X axis to 0 (YZ plane)` forces every point's X coordinate to 0.
- `Y axis to 0 (XZ plane)` forces every point's Y coordinate to 0.
- `Z axis to 0 (XY plane)` forces every point's Z coordinate to 0.

### Sphere Mapping

Sphere Mapping changes the placement surface without replacing the existing prime turn rules, step length modes, Additional Z movement, colors, markers, playback, or visual controls. When `Map to sphere` is enabled, each step moves along the surface of a centered sphere. The default start point is `x = 0`, `y = 0`, `z = sphere radius`.

The `Sphere radius` slider and number box both set the radius of that centered sphere. `Start axis` chooses which positive or negative X, Y, or Z axis the first point starts on. `Bounding sphere` shows or hides the guide, and `Solid color` changes it from the faint transparent guide to an opaque blue surface. `Solid color` is disabled when `Force flatten` is set to an axis. `Force flatten` still runs after the sphere point is mapped, so flattening X, Y, or Z can project the spherical walk onto a flat plane.

### Color Modes

Line color mode and Marker color mode can be changed independently. `By density` uses the path's 3D coordinates before Force flatten is applied: line density increases where many line segments pass through the same nearby space, and marker density increases where many prime markers have nearby markers.

### Equation Presets

All equation presets rotate the heading with `heading = rotateHeading(heading, axis, angle)`. The Axis equation and Angle equation boxes show the exact expressions used for calculation and remain editable for both built-in presets and `Custom`. The Axis box contains the three comma-separated axis expressions, while the Angle box contains the angle expression in radians. Selecting a built-in preset loads that preset's original expressions into the two boxes; any manual edits are temporary until another preset is selected. Saving settings or a named preset saves the current expressions without overwriting the built-in preset. These presets are adapted from recognizable mathematical curves, sequences, or systems; they are not exact textbook graph equations because this project uses `axis` and `angle` to rotate a heading vector.

Each preset uses this two-line format:

```text
axis = [xExpression, yExpression, zExpression]
angle = angleExpression
```

- `Lissajous curve`: `axis = [Math.sin(n * 0.13), Math.sin(primeIndex * 0.21), Math.cos(sum * 0.00017)]`; `angle = (Math.sin(n * 0.08) + Math.cos(primeIndex * 0.11)) * Math.PI / 3`.

- `Rose curve`: `axis = [Math.cos(primeIndex * 0.15) * Math.sin(primeIndex * 0.03), Math.cos(primeIndex * 0.15) * Math.cos(primeIndex * 0.03), Math.sin(n * 0.02)]`; `angle = Math.cos(primeIndex * 0.15) * Math.PI / 2`.

- `Archimedean spiral`: `axis = [Math.sin(primeIndex * 0.04), Math.cos(primeIndex * 0.04), Math.sin(n * 0.01)]`; `angle = (primeIndex * 0.002 + 0.1) * Math.PI`.

- `Logarithmic spiral inspired`: `axis = [Math.sin(primeIndex * 0.035 + Math.log(n + 1) * 0.8), Math.cos(primeIndex * 0.021 + Math.log(n + 1) * 1.1), Math.sin(primeGap * 0.31 + Math.log(n + 1) * 0.4)]`; `angle = (Math.sin(Math.log(n + 1) * 2.2) + Math.cos(primeIndex * 0.017)) * Math.PI / 3`.

- `Fermat spiral`: `axis = [Math.sin(Math.sqrt(primeIndex + 1) * 0.45), Math.cos(Math.sqrt(primeIndex + 1) * 0.45), Math.sin(n * 0.015)]`; `angle = Math.sqrt(primeIndex + 1) * Math.PI / 32`.

- `Golden angle phyllotaxis`: `axis = [Math.sin(primeIndex * 2.399963), Math.cos(primeIndex * 2.399963), Math.sin(Math.sqrt(primeIndex + 1) * 0.25)]`; `angle = Math.sqrt(primeIndex + 1) * Math.PI / 24`.

- `Harmonic oscillator`: `axis = [Math.sin(n * 0.04), Math.cos(n * 0.04), Math.sin(primeIndex * 0.04)]`; `angle = Math.sin(n * 0.04) * Math.PI / 2`.

- `Epicycloid-style motion`: `axis = [Math.cos(primeIndex * 0.05) + Math.cos(primeIndex * 0.17), Math.sin(primeIndex * 0.05) + Math.sin(primeIndex * 0.17), Math.sin(n * 0.01)]`; `angle = (Math.sin(primeIndex * 0.05) + Math.sin(primeIndex * 0.17)) * Math.PI / 3`.

- `Fourier-style wave sum`: `axis = [Math.sin(n * 0.03) + Math.sin(n * 0.09) / 2, Math.cos(primeIndex * 0.05) + Math.cos(primeIndex * 0.15) / 2, Math.sin(sum * 0.0002)]`; `angle = (Math.sin(n * 0.03) + Math.sin(n * 0.09) / 2) * Math.PI / 2`.

- `Prime number theorem inspired`: `axis = [Math.sin(n / Math.log(n + 1) * 0.01), Math.cos(primeIndex / Math.log(n + 1) * 0.15), Math.sin(sum / Math.log(n + 1) * 0.00003)]`; `angle = Math.PI / Math.log(n + 1)`.

The most directly prime-related preset is `Prime number theorem inspired` because logarithms are tied to prime distribution.

- `Custom` lets the user enter their own Axis and Angle expressions in separate boxes. The parser accepts `n`, `primeIndex`, `primeGap`, `sum`, `Math.PI`, `Math.E`, arithmetic operators, comparisons, ternary `? :`, and supported `Math` functions such as `Math.sin`, `Math.cos`, `Math.log`, `Math.min`, `Math.max`, `Math.abs`, `Math.sqrt`, and `Math.pow`.

## Screenshot Export

The Screenshot section captures the current render window as a PNG. The default export size is `1440p`, which renders at `2560 x 1440` without resizing the visible canvas.

Metadata can be placed `Below render` or `On render`. The export can include the live stats text, the active rule/equation settings, and sphere-mapping information.

## Implementation Notes

- Make durable viewer changes in `prime_playground.py`, then regenerate `prime_playground.html`.
- The loopback launcher stores settings and named presets in `.prime_playground_storage.json` beside the viewer, so they survive closing and reopening the portable app. That file is local user state and is ignored by Git. Directly opening the HTML file falls back to browser `localStorage`.
- `Line2` draw ranges are avoided; playback reveals prebuilt geometry by updating `instanceCount`.
- Visual-only controls should update in place when possible so playback continues.
- `OrbitControls` camera distance and the zoom slider are synchronized; keep them aligned when changing camera behavior.
- Finite speed range scales with total point count, with one final `Instant` stop.
- Axis-turn rules avoid parallel-axis no-ops by falling through to the next axis that changes the current heading.
- The runtime package is pinned to Three.js 0.166.1 and includes its license in `vendor/three/LICENSE`. Node/npm is not needed to run the tool.
