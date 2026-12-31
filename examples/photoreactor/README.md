# Photoreactor regression scene

The scene builder and input adapt Figure 1 of [Exploring Pt-Impregnated CdS/TiO₂ Heterostructures for CO₂ Photoreduction](https://doi.org/10.3390/nano14221809), *Nanomaterials* 14(22), 1809 (2024), by Lidia García-Santos, Javier Fernández-Catalá, Ángel Berenguer-Murcia and Diego Cazorla-Amorós. © 2024 the authors. The source figure is available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

This AI-assisted adaptation uses new vector geometry, typography and shading. Hose continuations, ports, molecular projections and the screen trace are illustrative reconstructions. No simultaneous flow or quantitative measurements should be inferred. Retain attribution and identify any further changes when sharing the adaptation.

Run `python examples/photoreactor/build.py outputs/reactor` in a checkout to create a scene, editing plan and separate provenance record. The original image and the local audit artifacts are not distributed here.

## Pixel checks

The [backend comparison](../../docs/svg_backend.md#复现实绘比较) checks 18 landmarks in each 200% preview. It samples visible hoses and streams, the product arrowhead, cylinder occlusion, the UV beam, the monitor trace and the inside and outside of the lens. Solid colours allow a difference of 12 per RGB channel. Shaded regions use channel contrasts. A failed check identifies the preview, landmark and artboard point. These checks cover this adaptation only. They do not validate the publication image or scientific interpretation.
