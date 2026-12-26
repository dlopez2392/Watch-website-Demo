# The 3D pipeline

Python: `$BL` (a venv with `pip install bpy fonttools brotli pillow pillow-avif-plugin numpy`). Everything runs headless on a CPU;
preview at <= 640 px and <= 24 samples with denoising.

## Conventions
- 1 Blender unit = 1 mm. Each watch is built at its **true** size.
- +Z out of the dial towards the eye, +Y to twelve o'clock, +X to three o'clock (the crown).
- z = 0 is the dial-side face of the mainplate; dial top is z = 0.4·k where k = diameter/39.
- `pipeline/data/watches.json` holds the specs, `calibre.json` the calibre, `pipeline/tex/<id>-*.png` the printed artwork.
- Builders are functions `build(spec, ctx) -> dict[str, bpy.types.Object]`; keys are **part names**, values are empties or
  meshes parented to `ctx.root`. Part names: `case, bezel, crown, crystal, caseback, dial, indexes, hour, minute, seconds,
  gmt, strap_a (12 o'clock side), strap_b, buckle` plus the movement parts from the exporter.
  Hands rotate about their object's origin on Z, modelled pointing to twelve.
- Every face has a material from `materials.NAMES`, assigned with `common.mat(name)`. Never invent a material name without adding it there.
- UVs: 1 UV unit = 10 mm, with **U running along the brushing/grain**. The dial face uses u = x/(2R)+0.5, v = y/(2R)+0.5.
- No razor edges anywhere: every machined edge carries a real bevel (0.04-0.25 mm, 2-3 segments) and custom normals are clean
  (`common.finish(obj)`), because edge highlights are what make metal read as metal.
- Budget per watch exterior: <= 350k triangles for film; `ctx.lod == 'web'` must give <= 90k.

## Files and owners
`common.py` toolkit · `materials.py` shaders · `case_dress.py` Codice, Lungarno · `case_sport.py` Tirreno, Doppio Fuso ·
`dial.py` dial body, indexes, lume · `hands.py` · `strap.py` strap and buckle · `movement.py` calibre ·
`stones.py` floors · `stage.py` light, camera, render settings · `assemble.py` puts a watch together.
Preview any module: `$BL pipeline/preview.py <module> <watch> <out.png> [view]`.
