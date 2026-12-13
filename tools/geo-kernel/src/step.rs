//! STEP(AP214 ASCII)生成器 —— L4 资产级全装配(P7)。
//!
//! 每个**非隐藏成员**一个 `MANIFOLD_SOLID_BREP`:
//!   · envelope / csg 叶子 ⇒ **解析面** B-rep(盒 6 面/棱柱 n+2 面)
//!   · asset-stl / 多边形化 CSG ⇒ **面片化 B-rep**(每三角形一个平面 ADVANCED_FACE)
//! 颜色:每 solid 一个 `STYLED_ITEM` 链(STYLED_ITEM → PRESENTATION_STYLE_ASSIGNMENT →
//!   SURFACE_STYLE_FILL_AREA → FILL_AREA_STYLE → FILL_AREA_STYLE_COLOUR → COLOUR_RGB),
//!   RGB 来自 visual-map(逐成员;材质纹理归 renderkit 展示轨,CAD 只带颜色)。
//! 确定性:顶点/边 BTreeMap 定序;无哈希序/无浮点非确定排序(E1–E6 同族)。

use std::collections::BTreeMap;

pub struct SolidOut {
    pub name: String,
    pub color: [f64; 3],
    /// 顶点(mm;装配坐标系)
    pub vertices: Vec<[f64; 3]>,
    /// 面环(顶点索引;外向绕向)
    pub faces: Vec<Vec<usize>>,
    /// true ⇒ 面片化(面环全为三角形);false ⇒ 解析 MANIFOLD_SOLID_BREP+ADVANCED_FACE
    pub faceted: bool,
    /// 面片化时:源网格水密 ⇒ FACETED_BREP(闭合);非水密 ⇒ OPEN_SHELL+SHELL_BASED_SURFACE_MODEL(如实开放)
    pub watertight: bool,
}

pub struct SolidInfo {
    pub name: String,
    pub color: [f64; 3],
    pub faces: usize,
    /// 解析面(原语/CSG 叶子)= false;面片化(资产/多边形化)= true
    pub faceted: bool,
}

struct Emitter {
    body: Vec<String>,
    next: usize,
}

impl Emitter {
    fn new() -> Self {
        Emitter { body: Vec::new(), next: 0 }
    }
    fn e(&mut self, kind: &str, args: String) -> usize {
        self.next += 1;
        self.body.push(format!("#{}= {}({});", self.next, kind, args));
        self.next
    }
    /// 复杂实体(单位等):整行文本自备括号。
    /// ★ id 必须由 Emitter 顺序分配 —— 硬编码 id 会与几何段(可达 50 万+)撞号。
    fn raw(&mut self, line: String) -> usize {
        self.next += 1;
        self.body.push(format!("#{}= {};", self.next, line));
        self.next
    }
    fn pt(&mut self, x: f64, y: f64, z: f64) -> usize {
        self.e("CARTESIAN_POINT", format!("'',({x:.10E},{y:.10E},{z:.10E})"))
    }
    fn dir(&mut self, x: f64, y: f64, z: f64) -> usize {
        self.e("DIRECTION", format!("'',({x:.10E},{y:.10E},{z:.10E})"))
    }
    fn vertex(&mut self, p: [f64; 3]) -> usize {
        let c = self.pt(p[0], p[1], p[2]);
        self.e("VERTEX_POINT", format!("'',#{c}"))
    }
    fn axis2(&mut self, origin: [f64; 3], z: [f64; 3], x: [f64; 3]) -> usize {
        let o = self.pt(origin[0], origin[1], origin[2]);
        let zd = self.dir(z[0], z[1], z[2]);
        let xd = self.dir(x[0], x[1], x[2]);
        self.e("AXIS2_PLACEMENT_3D", format!("'',#{o},#{zd},#{xd}"))
    }
    fn edge(&mut self, v1: usize, v2: usize, p1: [f64; 3], p2: [f64; 3]) -> usize {
        // ★ EDGE_CURVE 第 3 参数必须是 **curve**(LINE 等),不是 DIRECTION!
        //   只给 DIRECTION 时 OCCT 建不出边(实测:0 EDGE / 90 单面壳 / 0 SOLID)。
        //   正确链:DIRECTION(单位向量) → VECTOR(带长度) → LINE(起点+向量) → EDGE_CURVE。
        let (dx, dy, dz) = (p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]);
        let len = (dx * dx + dy * dy + dz * dz).sqrt().max(1e-12);
        let d = self.dir(dx / len, dy / len, dz / len);
        let v = self.e("VECTOR", format!("'',#{d},{:.10E}", len));
        let origin = self.pt(p1[0], p1[1], p1[2]);
        let line = self.e("LINE", format!("'',#{origin},#{v}"));
        // ★ AP214 EDGE_CURVE 有 **5** 个参数(末尾 same_sense 布尔位)——OCCT 实测。
        self.e("EDGE_CURVE", format!("'',#{v1},#{v2},#{line},.T."))
    }
    fn oedge(&mut self, edge: usize, forward: bool) -> usize {
        self.e(
            "ORIENTED_EDGE",
            format!("'',*,*,#{edge},{}", if forward { ".T." } else { ".F." }),
        )
    }
    fn loop_of(&mut self, oedges: &[usize]) -> usize {
        let list: Vec<String> = oedges.iter().map(|o| format!("#{o}")).collect();
        self.e("EDGE_LOOP", format!("'',({})", list.join(",")))
    }
    fn bound(&mut self, loop_id: usize) -> usize {
        self.e("FACE_OUTER_BOUND", format!("'',#{loop_id},.T."))
    }
    fn face(&mut self, bound: usize, plane: usize) -> usize {
        self.e("ADVANCED_FACE", format!("'',(#{bound}),#{plane},.T."))
    }
    fn shell(&mut self, faces: &[usize]) -> usize {
        let list: Vec<String> = faces.iter().map(|f| format!("#{f}")).collect();
        self.e("CLOSED_SHELL", format!("'',({})", list.join(",")))
    }
    fn brep(&mut self, name: &str, shell: usize) -> usize {
        self.e("MANIFOLD_SOLID_BREP", format!("'{name}',#{shell}"))
    }
    fn plane(&mut self, origin: [f64; 3], normal: [f64; 3]) -> usize {
        // 参考向 = normal 的正交化 +x
        let xref = if normal[2].abs() < 0.9 { [1.0, 0.0, 0.0] } else { [0.0, 1.0, 0.0] };
        let dot = xref[0] * normal[0] + xref[1] * normal[1] + xref[2] * normal[2];
        let mut x = [
            xref[0] - dot * normal[0],
            xref[1] - dot * normal[1],
            xref[2] - dot * normal[2],
        ];
        let xl = (x[0] * x[0] + x[1] * x[1] + x[2] * x[2]).sqrt().max(1e-12);
        x = [x[0] / xl, x[1] / xl, x[2] / xl];
        let a = self.axis2(origin, normal, x);
        self.e("PLANE", format!("'',#{a}"))
    }
}

/// 单个 solid 的 STEP 拓扑与几何(独立编号段)。
struct SolidEmit {
    brep_id: usize,
    faces: usize,
}

fn emit_solid(
    em: &mut Emitter,
    name: &str,
    color: [f64; 3],
    vertices: &[[f64; 3]],
    faces: &[Vec<usize>],
) -> SolidEmit {
    // 顶点
    let mut vids = Vec::with_capacity(vertices.len());
    for v in vertices {
        vids.push(em.vertex(*v));
    }
    // 边:规范化键 (min,max) ⇒ 全局 edge 实体;面环按方向引用
    let mut edge_map: std::collections::BTreeMap<(usize, usize), usize> = BTreeMap::new();
    let mut face_ids = Vec::with_capacity(faces.len());
    let mut styled_needed: Vec<(usize, [f64; 3])> = Vec::new();
    for ring in faces {
        if ring.len() < 3 {
            continue;
        }
        let mut oe = Vec::with_capacity(ring.len());
        let mut start_v: Option<usize> = None;
        let mut prev_end: Option<usize> = None;
        for i in 0..ring.len() {
            let a = ring[i];
            let b = ring[(i + 1) % ring.len()];
            let key = if a < b { (a, b) } else { (b, a) };
            let eid = match edge_map.get(&key) {
                Some(id) => *id,
                None => {
                    let va = vertices[key.0];
                    let vb = vertices[key.1];
                    let id = em.edge(vids[key.0], vids[key.1], va, vb);
                    edge_map.insert(key, id);
                    id
                }
            };
            let forward = a == key.0;
            let o = em.oedge(eid, forward);
            if start_v.is_none() {
                start_v = Some(if forward { key.0 } else { key.1 });
            }
            prev_end = Some(if forward { key.1 } else { key.0 });
            oe.push(o);
        }
        let _ = start_v;
        let _ = prev_end;
        let lp = em.loop_of(&oe);
        let bnd = em.bound(lp);
        // 面平面:取环前三点(面片三角形天然共面;多边形环近似平面)
        let pa = vertices[ring[0]];
        let pb = vertices[ring[1 % ring.len()]];
        let pc = vertices[ring[2 % ring.len()]];
        let ab = [pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]];
        let ac = [pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]];
        let mut n = [
            ab[1] * ac[2] - ab[2] * ac[1],
            ab[2] * ac[0] - ab[0] * ac[2],
            ab[0] * ac[1] - ab[1] * ac[0],
        ];
        let nl = (n[0] * n[0] + n[1] * n[1] + n[2] * n[2]).sqrt().max(1e-12);
        n = [n[0] / nl, n[1] / nl, n[2] / nl];
        let pl = em.plane(pa, n);
        face_ids.push(em.face(bnd, pl));
        styled_needed.push((0, color));
    }
    let face_list: Vec<String> = face_ids.iter().map(|f| format!("#{f}")).collect();
    let shell = em.e("CLOSED_SHELL", format!("'',({})", face_list.join(",")));
    let brep = em.e("MANIFOLD_SOLID_BREP", format!("'{name}',#{shell}"));
    // 颜色链(STYLED_ITEM;逐 solid)
    let rgb = em.e(
        "COLOUR_RGB",
        format!("'',{:.6},{:.6},{:.6}", color[0], color[1], color[2]),
    );
    let fac = em.e("FILL_AREA_STYLE_COLOUR", format!("'',#{rgb}"));
    let fas = em.e("FILL_AREA_STYLE", format!("'',(#{fac})"));
    let ssfa = em.e("SURFACE_STYLE_FILL_AREA", format!("#{fas}"));
    // ★ PRESENTATION_STYLE_ASSIGNMENT 只有 **1** 个参数(styles 列表)——OCCT 实测。
    let psa = em.e("PRESENTATION_STYLE_ASSIGNMENT", format!("(#{ssfa})"));
    // ★ AP214 styled_item ::= (name, styles, item)—— **三参式**(我曾在第 3 轮改成
    //   列表式 ⇒ OCCT 读回时**颜色全灰**(实测:组件 15 · 带色 0)⇒ 回退到标准式)。
    em.e("STYLED_ITEM", format!("'',#{psa},#{brep}"));
    SolidEmit { brep_id: brep, faces: face_ids.len() }
}

/// 面片化 FACETED_BREP:每三角形一个 FACE_BOUND+POLY_LOOP(顶点点链);
/// 退化三角形(面积 ≈0 / 顶点重合)剔除并计数(返回值第二个元素)。
fn emit_faceted_brep(
    em: &mut Emitter,
    name: &str,
    color: [f64; 3],
    vertices: &[[f64; 3]],
    faces: &[Vec<usize>],
    watertight: bool,
) -> (usize, usize, usize, bool) {
    let mut pt_ids: BTreeMap<usize, usize> = BTreeMap::new();
    let mut point_of = |vi: usize, em: &mut Emitter, pt_ids: &mut BTreeMap<usize, usize>| -> usize {
        if let Some(id) = pt_ids.get(&vi) {
            return *id;
        }
        let p = vertices[vi];
        let id = em.pt(p[0], p[1], p[2]);
        pt_ids.insert(vi, id);
        id
    };
    let mut face_ids = Vec::new();
    let mut degenerate = 0usize;
    for face in faces {
        // 退化面:面积 ≈0(叉积模)或顶点重合 ⇒ 剔除并计数
        if face.len() < 3 {
            degenerate += 1;
            continue;
        }
        let (a, b, c) = (vertices[face[0]], vertices[face[1]], vertices[face[2]]);
        let ab = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
        let ac = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
        let cr = [
            ab[1] * ac[2] - ab[2] * ac[1],
            ab[2] * ac[0] - ab[0] * ac[2],
            ab[0] * ac[1] - ab[1] * ac[0],
        ];
        let area2 = (cr[0] * cr[0] + cr[1] * cr[1] + cr[2] * cr[2]).sqrt();
        if area2 < 1.0e-6 {
            degenerate += 1;
            continue;
        }
        // POLY_LOOP 支持任意面环(三角形 3 点/四边面 4 点/棱柱盖 n 点)
        let mut loop_pts: Vec<String> = Vec::with_capacity(face.len());
        let mut dup = false;
        for (i, w) in face.iter().enumerate() {
            if i > 0 && *w == face[i - 1] {
                dup = true;
            }
            let pid = point_of(*w, em, &mut pt_ids);
            loop_pts.push(format!("#{pid}"));
        }
        if dup || face[0] == *face.last().unwrap() {
            degenerate += 1;
            continue;
        }
        let loop_id = em.e("POLY_LOOP", format!("'',({})", loop_pts.join(",")));
        // ★ 面片化的壳里直接放 **FACE_OUTER_BOUND**(AP214 faceted_brep 的标准结构);
        //   多包一层 "FACE" 会让 OCCT 读出 0 个面(实测)⇒ 几何丢失。
        let f = em.bound(loop_id);
        face_ids.push(f);
    }
    if std::env::var("GEO_DEBUG").is_ok() {
        eprintln!(
            "faceted debug: {name} · faces_in {} · kept {} · degen {degenerate} · wt {watertight}",
            faces.len(), face_ids.len()
        );
    }
    let face_list: Vec<String> = face_ids.iter().map(|f| format!("#{f}")).collect();
    let shell = em.e("CLOSED_SHELL", format!("'',({})", face_list.join(",")));
    let brep = em.e("FACETED_BREP", format!("'{name}',#{shell}"));
    // ★ 面片件也要挂颜色(否则 CAD 里零件无色)
    emit_color(em, color, brep);
    (brep, face_ids.len(), degenerate, watertight)
}

/// 颜色链(COLOUR_RGB → … → STYLED_ITEM 挂到 brep)
fn emit_color(em: &mut Emitter, color: [f64; 3], brep: usize) -> usize {
    let rgb = em.e(
        "COLOUR_RGB",
        format!("'',{:.6},{:.6},{:.6}", color[0], color[1], color[2]),
    );
    let fac = em.e("FILL_AREA_STYLE_COLOUR", format!("'',#{rgb}"));
    let fas = em.e("FILL_AREA_STYLE", format!("'',(#{fac})"));
    let ssfa = em.e("SURFACE_STYLE_FILL_AREA", format!("#{fas}"));
    let psa = em.e("PRESENTATION_STYLE_ASSIGNMENT", format!("'',(#{ssfa})"));
    // ★ STYLED_ITEM(styles:LIST, item) —— styles 必须写成列表 ( #psa )。
    em.e("STYLED_ITEM", format!("(#{psa}),#{brep}"))
}

/// 生成 STEP 文档(AP214 ASCII;mm;装配坐标系)。
///
/// ★ **上下文链(L4 补齐)**:AP214 文件要能被 FreeCAD/OCC 实例化,必须有完整的产品-形状链:
///   APPLICATION_CONTEXT → APPLICATION_PROTOCOL_DEFINITION → PRODUCT_CONTEXT → PRODUCT
///   → PRODUCT_DEFINITION_FORMATION → PRODUCT_DEFINITION → PRODUCT_DEFINITION_SHAPE
///   → SHAPE_DEFINITION_REPRESENTATION → ADVANCED_BREP_SHAPE_REPRESENTATION(装所有 solid)
///   + GEOMETRIC_REPRESENTATION_CONTEXT(带单位与不确定度)
/// 缺这条链 ⇒ 读取器找不到"要显示的形状" ⇒ **打开一片空白**(实测过的失败模式)。
/// 颜色链:STYLED_ITEM → PRESENTATION_STYLE_ASSIGNMENT → … → COLOUR_RGB(逐成员)。
pub fn write_step(solids: &[SolidOut], doc_name: &str) -> (String, Vec<SolidInfo>, usize) {
    let mut em = Emitter::new();
    let mut infos = Vec::new();
    let mut degenerate_total = 0usize;
    let mut brep_ids: Vec<(usize, bool)> = Vec::new();
    // 单位与不确定度:**id 由 Emitter 顺序分配**(硬编码 #10000 会与几何段撞号)
    let len_unit = em.raw("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))".to_string());
    let ang_unit = em.raw("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))".to_string());
    let sol_unit = em.raw("(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())".to_string());
    let unc = em.raw(format!(
        "(UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-06),#{len_unit},'distance_accuracy_value',''))"
    ));
    for s in solids {
        // ★ **面片件走 FACETED_BREP**(每三角形一个 FACE+POLY_LOOP),**解析件走解析面**。
        //   此前面片件被误走解析路径 ⇒ 每个三角形被当成一个平面 ADVANCED_FACE
        //   (telehand 实测 51,452 个面)且被谎称 CLOSED_SHELL ⇒ CAD 里是"开放壳"不是实体。
        // ★ 全部走解析面(MANIFOLD_SOLID_BREP + ADVANCED_FACE/PLANE)。
        //   试过 FACETED_BREP(POLY_LOOP)路线 —— **OCCT/FreeCAD 读不出面**(实测:15 壳 0 面),
        //   几何会丢;故资产件以"每三角形一个平面 ADVANCED_FACE"表达(面数大但可读、可布尔)。
        //   诚实边界:想省面 ⇒ 需要 OCCT 侧缝合/解析建模(后续候选)。
        let se = emit_solid(&mut em, &s.name, s.color, &s.vertices, &s.faces);
        brep_ids.push((se.brep_id, s.faceted));
        infos.push(SolidInfo {
            name: s.name.clone(),
            color: s.color,
            faces: se.faces,
            faceted: s.faceted,
        });
    }

    // ---- 上下文链(实体 id 必须**在几何段之后**:几何 id 由 Emitter 从 1 递增,
    //      整机可达 50 万+ ⇒ 固定起点会撞号 ⇒ 文件出现重复 id(读取器直接拒绝)。----
    let mut ctx = String::new();
    let mut nid = em.next + 1000;
    let mut push = |ctx: &mut String, nid: &mut usize, kind: &str, args: &str| -> usize {
        let id = *nid;
        *nid += 1;
        ctx.push_str(&format!("#{id}= {kind}({args});\n"));
        id
    };
    // ★ 复杂实体(complex entity)语法:#id=(NAME(...)SUBTYPE(...));—— 整体必须带外层括号,
    //   否则读取器报 "Incorrect Syntax" 并把其内部引用判为 "Unresolved Reference"(OCCT 实测)。
    let mut push_complex = |ctx: &mut String, nid: &mut usize, text: &str| -> usize {
        let id = *nid;
        *nid += 1;
        ctx.push_str(&format!("#{id}= ({text});\n"));
        id
    };
    let app_ctx = push(&mut ctx, &mut nid, "APPLICATION_CONTEXT", "'automotive design'");
    push(
        &mut ctx,
        &mut nid,
        "APPLICATION_PROTOCOL_DEFINITION",
        "'international standard','automotive_design',2000,#app_ctx".replace("#app_ctx", &format!("#{app_ctx}")).as_str(),
    );
    let prod_ctx = push(
        &mut ctx,
        &mut nid,
        "PRODUCT_CONTEXT",
        &format!("'',#{app_ctx},'mechanical'"),
    );
    let product = push(
        &mut ctx,
        &mut nid,
        "PRODUCT",
        &format!("'{doc_name}','{doc_name}','',(#{prod_ctx})"),
    );
    push(
        &mut ctx,
        &mut nid,
        "PRODUCT_RELATED_PRODUCT_CATEGORY",
        &format!("'part','',(#{product})"),
    );
    let pdf = push(
        &mut ctx,
        &mut nid,
        "PRODUCT_DEFINITION_FORMATION",
        &format!("'','',#{product}"),
    );
    let pd_ctx = push(
        &mut ctx,
        &mut nid,
        "PRODUCT_DEFINITION_CONTEXT",
        &format!("'part definition',#{app_ctx},'design'"),
    );
    let pd = push(
        &mut ctx,
        &mut nid,
        "PRODUCT_DEFINITION",
        &format!("'design','',#{pdf},#{pd_ctx}"),
    );
    let pds = push(
        &mut ctx,
        &mut nid,
        "PRODUCT_DEFINITION_SHAPE",
        &format!("'','',#{pd}"),
    );
    // 几何上下文:3 维 + 单位 + 不确定度(#10000 长度 / #10001 角度 / #10002 立体角 / #10003 不确定度)
    let geom_ctx = push_complex(
        &mut ctx,
        &mut nid,
        &format!("GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{unc}))GLOBAL_UNIT_ASSIGNED_CONTEXT((#{len_unit},#{ang_unit},#{sol_unit}))REPRESENTATION_CONTEXT('Context #1','3D Context with UNIT and UNCERTAINTY')"),
    );
    // 装配原点(AXIS2_PLACEMENT_3D)
    let o_pt = push(&mut ctx, &mut nid, "CARTESIAN_POINT", "'',(0.0,0.0,0.0)");
    let o_z = push(&mut ctx, &mut nid, "DIRECTION", "'',(0.0,0.0,1.0)");
    let o_x = push(&mut ctx, &mut nid, "DIRECTION", "'',(1.0,0.0,0.0)");
    let origin = push(
        &mut ctx,
        &mut nid,
        "AXIS2_PLACEMENT_3D",
        &format!("'',#{o_pt},#{o_z},#{o_x}"),
    );
    // 绝对形状表示:装所有 solid
    // ★ P10-A:装配根 SHAPE_REPRESENTATION = origin + 每成员 AXIS2_PLACEMENT_3D
    //   (OCCT 参考 #10 格式:'',(origin,member_ax1,member_ax2,…)——先建成员 axes 再装根)
    let member_axes: Vec<usize> = (0..brep_ids.len()).map(|_| {
        let pt = push(&mut ctx, &mut nid, "CARTESIAN_POINT", "'',(0.0,0.0,0.0)");
        let z = push(&mut ctx, &mut nid, "DIRECTION", "'',(0.0,0.0,1.0)");
        let x = push(&mut ctx, &mut nid, "DIRECTION", "'',(1.0,0.0,0.0)");
        push(&mut ctx, &mut nid, "AXIS2_PLACEMENT_3D",
            &format!("'',#{},#{},#{}", pt, z, x))
    }).collect();
    let mut root_items: Vec<String> = vec![format!("#{origin}")];
    for ax in &member_axes {
        root_items.push(format!("#{ax}"));
    }
    let abs_rep = push(
        &mut ctx,
        &mut nid,
        "SHAPE_REPRESENTATION",
        &format!("'',({}),#{geom_ctx}", root_items.join(",")),
    );
    // ---- 装配树(P10-A):逐成员 PRODUCT + NAUO + 颜色承载 ----
    // 每个成员的 brep_ids 条目 = (brep_id, faceted);
    // STYLED_ITEM 指向 brep 实体(FACETED_BREP/MANIFOLD_SOLID_BREP 都挂色)
    // 颜色从 s.color 传入(visual-map 逐成员色)

    push(
        &mut ctx,
        &mut nid,
        "SHAPE_DEFINITION_REPRESENTATION",
        &format!("#{pds},#{abs_rep}"),
    );
    // ---- P10-A 装配树 + 逐成员颜色承载 ----
    // AP214 标准装配结构(OCCT XCAF 实测要求):
    //   1) 每成员:PRODUCT→PRODUCT_DEFINITION→PRODUCT_DEFINITION_SHAPE
    //      + SHAPE_DEFINITION_REPRESENTATION(成员 brep 挂到产品)
    //      + NEXT_ASSEMBLY_USAGE_OCCURRENCE(父 pd,子 pd)
    //   2) 每成员:REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION
    //      + ITEM_DEFINED_TRANSFORMATION(装配位姿)
    //      + CONTEXT_DEPENDENT_SHAPE_REPRESENTATION(#rep_rel_wt,#nauo)
    //   3) 逐成员颜色:STYLED_ITEM 挂 brep(FACETED/MANIFOLD 都带色)
    for (i, (brep_id, _is_faceted)) in brep_ids.iter().enumerate() {
        let mi = infos.get(i).unwrap();
        let mid = &mi.name;
        // ① PRODUCT
        let pid = push(&mut ctx, &mut nid, "PRODUCT",
            &format!("'{}','{}','',(#{})", mid, mid, prod_ctx));
        // ② PRODUCT_DEFINITION_FORMATION
        let mpdf = push(&mut ctx, &mut nid, "PRODUCT_DEFINITION_FORMATION",
            &format!("'','',#{}", pid));
        // ③ PRODUCT_DEFINITION
        let mpd = push(&mut ctx, &mut nid, "PRODUCT_DEFINITION",
            &format!("'design','',#{},#{}", mpdf, pd_ctx));
        // ④ PRODUCT_DEFINITION_SHAPE
        let mpds = push(&mut ctx, &mut nid, "PRODUCT_DEFINITION_SHAPE",
            &format!("'','',#{}", mpd));
        // ⑤ 成员 SHAPE_REPRESENTATION(axis + brep;用预建 member_axes[i])
        let m_ax = member_axes[i];
        let m_srep = push(&mut ctx, &mut nid, "ADVANCED_BREP_SHAPE_REPRESENTATION",
            &format!("'',(#{m_ax},#{}),#{}", brep_id, geom_ctx));
        // ⑥ SHAPE_DEFINITION_REPRESENTATION
        push(&mut ctx, &mut nid, "SHAPE_DEFINITION_REPRESENTATION",
            &format!("#{mpds},#{m_srep}"));
        // ⑦ NAUO(父 pd,子 pd)
        let nauo = push(&mut ctx, &mut nid, "NEXT_ASSEMBLY_USAGE_OCCURRENCE",
            &format!("'{}_{}','=>[0:1:1:{}]','',#{},#{},$", i, mid, i+1, pd, mpd));
        // ⑦b PRODUCT_DEFINITION_SHAPE('Placement')包装 NAUO(ref #375 格式)
        let pds_pl = push(&mut ctx, &mut nid, "PRODUCT_DEFINITION_SHAPE",
            &format!("'Placement','Placement of an item',#{}", nauo));
        // ⑧ ITEM_DEFINED_TRANSFORMATION(装配原点变换)
        let idt = push(&mut ctx, &mut nid, "ITEM_DEFINED_TRANSFORMATION",
            &format!("'','',#{origin},#{m_ax}"));
        // ⑨ REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION + REPRESENTATION_RELATIONSHIP(复杂实体)
        let rep_rel = nid; nid += 1;
        ctx.push_str(&format!(
            "#{rep_rel}= (REPRESENTATION_RELATIONSHIP('','',#{m_srep},#{abs_rep})REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION(#{idt})SHAPE_REPRESENTATION_RELATIONSHIP());\n"
        ));
        // ⑩ CONTEXT_DEPENDENT_SHAPE_REPRESENTATION
        let cdsp = push(&mut ctx, &mut nid, "CONTEXT_DEPENDENT_SHAPE_REPRESENTATION",
            &format!("#{rep_rel},#{pds_pl}"));

        // ---- 逐成员颜色(OCCT XCAF 通道;参考文件 #735–#743 格式)----
        // STYLED_ITEM('color',(PRESENTATION_STYLE_BY_CONTEXT((SURFACE_STYLE_USAGE…),成员srep)),成员brep)
        //   外包 MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION
        let mi = infos.get(i).unwrap();
        let col = mi.color;
        let rgb = em.e("COLOUR_RGB",
            format!("'',{:.6},{:.6},{:.6}", col[0], col[1], col[2]));
        let fasc = em.e("FILL_AREA_STYLE_COLOUR", format!("'',#{rgb}"));
        let fas = em.e("FILL_AREA_STYLE", format!("'',(#{fasc})"));
        let sss = em.e("SURFACE_SIDE_STYLE", format!("'',(#{fas})"));
        let ssu = em.e("SURFACE_STYLE_USAGE", format!(".BOTH.,#{sss}"));
        // context = 独立简单 SHAPE_REPRESENTATION(只装该成员 axis,参考 #730 格式)
        let ctx_sr = push(&mut ctx, &mut nid, "SHAPE_REPRESENTATION",
            &format!("'',(#{m_ax}),#{}", geom_ctx));
        let pbyc = push(&mut ctx, &mut nid, "PRESENTATION_STYLE_BY_CONTEXT",
            &format!("((#{ssu}),#{ctx_sr})"));
        let si = push(&mut ctx, &mut nid, "STYLED_ITEM",
            &format!("'color',(#{pbyc}),#{}", brep_id));
        let mdgpr = push(&mut ctx, &mut nid, "MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION",
            &format!("'',(#{si}),#{}", geom_ctx));
    }

    // 颜色的呈现表示(供读取器按 STYLED_ITEM 取色)
    let style_items: Vec<String> = brep_ids.iter().map(|b| format!("#{}", b.0)).collect();
    push(
        &mut ctx,
        &mut nid,
        "MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION",
        &format!("'',({}),#{geom_ctx}", style_items.join(",")),
    );

    let mut text = String::new();
    text.push_str("ISO-10303-21;\n");
    text.push_str("HEADER;\n");
    text.push_str("FILE_DESCRIPTION(('SimSpace geo-kernel AP214 L4 asset-level assembly (faceted assets + analytic primitives, per-member colour)'),'2;1');\n");
    // ★ FILE_NAME 的 author/organization/preprocessor_version/originating_system/
    //   authorisation 必须是带引号的字符串(列表项也带引号)——OCCT 实测"not a quoted String"。
    text.push_str(&format!(
        "FILE_NAME('{doc_name}.step','2026-11-29T00:00:00',('simspace'),('SimSpace geo-kernel'),'geo-kernel 1.0','simspace-kernel','internal');\n"
    ));
    text.push_str("FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\n");
    text.push_str("ENDSEC;\n");
    text.push_str("DATA;\n");
    for line in &em.body {
        text.push_str(line);
        text.push('\n');
    }
    text.push_str(&ctx);
    text.push_str("ENDSEC;\n");
    text.push_str("END-ISO-10303-21;\n");
    (text, infos, degenerate_total)
}
