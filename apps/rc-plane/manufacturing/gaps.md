# rc-plane 制造缺口(E2 · 2026-12-28 · 如实登记)

1. **外购件 datasheet 缺失**:电机(7.4 V / k_t 0.0012 / R 1.2 Ω)· 舵机 ×2(额定力矩口径)· 桨轴 ⌀3 · ⌀3 H7 销钉 ×4 —— 型号/供应商/额定值真源待登记。
2. **电池/接收机**:源树 derived.json 未列细目 ⇒ 数量/规格缺口。
3. **椴木 3 mm 密度**:见 material_gaps.md。
4. **网格体账**:mesh-reconciliation Δ 12/14 件 >1%(build_meshes.py 尚有分解缺陷)⇒ 几何通道(geometry.mapping/asset_mesh)未接入空间 ⇒ R7。
5. **拼版机器产物**:nest-sheet DXF 为源树产物引用;下料机格式(G-code 等)未交付。
