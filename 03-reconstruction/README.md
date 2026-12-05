# Step 03 — Editable project reconstruction

[Back to project overview](../README.md)

**Status: no public implementation yet.**

**Private result.** One HomeServer 4.4 installation was reconstructed with private, installation-specific tooling:
- Expert compiled the editable project;
- it was [audited](../04-validation/AUDIT.md) against the original program download;
- its owner transferred it to the original device, where it was confirmed ([audit notes](../04-validation/AUDIT.md#confirmation-on-the-device)).

The method and every confirmed format fact are documented here. The generator itself is not published: it still contains installation-specific steps, and a generic, tested version does not exist yet.

Goal: a public tool that reconstructs decoded project data as an editable HS3/HS4 engineering project. It must report missing information rather than invent it. No claim of complete or compatible reconstruction is made for other installations or firmware versions.

Research: [editable format notes](FORMAT-NOTES.md) and [QuadConfig template metadata](QUADCONFIG-TEMPLATES.md).
