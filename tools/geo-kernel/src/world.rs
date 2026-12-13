//! 世界函数渲染器(world renderer)—— F_assembly 的"观测即函数求值"呈现轨。
//!
//! 思想(用户拍板):整个世界是一个坐标函数 W(p) —— 给定空间一点,返回"这点被哪个实体
//! 占据、距最近表面多远"。渲染 = 沿视线对这个函数做球体步进(sphere tracing),命中即
//! 该像素的颜色与深度。遮挡/深度/颜色全部由**同一个函数**给出,无画家算法、无近似排序。
//!
//! 加速:全实体三角形建**统一均匀网格**(保守插入),查询按环扩展找最近三角形——
//! 均摊 O(1),证据轨口径 = 纯平色(颜色==实体,逐像素可机检)。
//! 确定性:固定相机、固定步进上限、网格构建有序、无随机 —— 同输入逐字节同输出。

/// 世界函数的一个实体:名字 + 世界坐标三角形 + 证据轨颜色。
pub struct WorldEntity {
    pub name: String,
    pub color: [u8; 3],
}

/// 统一均匀网格:cell → 落入该 cell 包络的 (实体序号, 三角形序号)。
struct TriGrid {
    lo: [f64; 3],
    hi: [f64; 3],
    cell: f64,
    nx: usize,
    ny: usize,
    nz: usize,
    cells: Vec<Vec<(u32, u32)>>,
}

impl TriGrid {
    fn build(tris: &[[[f64; 3]; 3]], entity_of: &[u32], target_cells: usize) -> TriGrid {
        let mut lo = [f64::INFINITY; 3];
        let mut hi = [f64::NEG_INFINITY; 3];
        for t in tris {
            for v in t {
                for i in 0..3 {
                    lo[i] = lo[i].min(v[i]);
                    hi[i] = hi[i].max(v[i]);
                }
            }
        }
        // 外扩一点,避免边界查询越界
        for i in 0..3 {
            let pad = (hi[i] - lo[i]).max(1.0) * 0.02 + 1.0;
            lo[i] -= pad;
            hi[i] += pad;
        }
        let span = (hi[0] - lo[0]) * (hi[1] - lo[1]) * (hi[2] - lo[2]).max(1.0);
        let side = (span.max(1.0)).cbrt();
        let cell = (side / (target_cells as f64).cbrt()).max(1.0);
        let nx = ((hi[0] - lo[0]) / cell).ceil() as usize + 1;
        let ny = ((hi[1] - lo[1]) / cell).ceil() as usize + 1;
        let nz = ((hi[2] - lo[2]) / cell).ceil() as usize + 1;
        let mut cells: Vec<Vec<(u32, u32)>> = vec![Vec::new(); nx * ny * nz];
        for (ti, t) in tris.iter().enumerate() {
            let mut tlo = [f64::INFINITY; 3];
            let mut thi = [f64::NEG_INFINITY; 3];
            for v in t {
                for i in 0..3 {
                    tlo[i] = tlo[i].min(v[i]);
                    thi[i] = thi[i].max(v[i]);
                }
            }
            let x0 = (((tlo[0] - lo[0]) / cell).floor() as isize).max(0) as usize;
            let x1 = (((thi[0] - lo[0]) / cell).floor() as isize).min(nx as isize - 1) as usize;
            let y0 = (((tlo[1] - lo[1]) / cell).floor() as isize).max(0) as usize;
            let y1 = (((thi[1] - lo[1]) / cell).floor() as isize).min(ny as isize - 1) as usize;
            let z0 = (((tlo[2] - lo[2]) / cell).floor() as isize).max(0) as usize;
            let z1 = (((thi[2] - lo[2]) / cell).floor() as isize).min(nz as isize - 1) as usize;
            for x in x0..=x1 {
                for y in y0..=y1 {
                    for z in z0..=z1 {
                        cells[(x * ny + y) * nz + z].push((entity_of[ti], ti as u32));
                    }
                }
            }
        }
        TriGrid { lo, hi, cell, nx, ny, nz, cells }
    }

    pub fn grid_bbox(&self) -> ([f64; 3], [f64; 3]) {
        (self.lo, self.hi)
    }

    fn cell_index(&self, p: [f64; 3]) -> Option<(usize, usize, usize)> {
        let x = (((p[0] - self.lo[0]) / self.cell).floor() as isize).max(0);
        let y = (((p[1] - self.lo[1]) / self.cell).floor() as isize).max(0);
        let z = (((p[2] - self.lo[2]) / self.cell).floor() as isize).max(0);
        if x >= self.nx as isize || y >= self.ny as isize || z >= self.nz as isize {
            return None;
        }
        Some((x as usize, y as usize, z as usize))
    }

    /// 最近三角形查询:从查询点所在 cell 起按环扩展,带距离下界剪枝。
    /// 返回 (实体序号, 三角形序号, 精确距离)。
    fn nearest(&self, tris: &[[[f64; 3]; 3]], p: [f64; 3]) -> (u32, u32, f64) {
        let (cx, cy, cz) = match self.cell_index(p) {
            Some(c) => c,
            None => return (u32::MAX, u32::MAX, f64::INFINITY),
        };
        let mut best = (u32::MAX, u32::MAX, f64::INFINITY);
        let max_ring = self.nx.max(self.ny).max(self.nz);
        for ring in 0..max_ring {
            // 环下界剪枝:cell 尺寸 × (ring-1) ≥ best 距离 ⇒ 环外不可能有更近者
            if best.2 < (ring.saturating_sub(1)) as f64 * self.cell {
                break;
            }
            let mut candidates: Vec<(u32, u32)> = Vec::new();
            for x in (cx.saturating_sub(ring))..=((cx + ring).min(self.nx - 1)) {
                for y in (cy.saturating_sub(ring))..=((cy + ring).min(self.ny - 1)) {
                    for z in (cz.saturating_sub(ring))..=((cz + ring).min(self.nz - 1)) {
                        // Chebyshev 距离 == ring 才是"环"(内圈已查过)
                        let cheb = x.abs_diff(cx).max(y.abs_diff(cy)).max(z.abs_diff(cz));
                        if cheb != ring {
                            continue;
                        }
                        candidates.extend(self.cells[(x * self.ny + y) * self.nz + z].iter().copied());
                    }
                }
            }
            for (ei, ti) in &candidates {
                let d = point_tri_dist(p, &tris[*ti as usize]);
                if d < best.2 {
                    best = (*ei, *ti, d);
                }
            }
            if ring == 0 && candidates.is_empty() {
                continue;
            }
        }
        best
    }
}

/// 点到三角形精确距离(标准三区域算法,mm)。
fn point_tri_dist(p: [f64; 3], t: &[[f64; 3]; 3]) -> f64 {
    let ab = sub(t[1], t[0]);
    let ac = sub(t[2], t[0]);
    let ap = sub(p, t[0]);
    let d1 = dot(ab, ap);
    let d2 = dot(ac, ap);
    if d1 <= 0.0 && d2 <= 0.0 {
        return len(ap);
    }
    let bp = sub(p, t[1]);
    let d3 = dot(ab, bp);
    let d4 = dot(ac, bp);
    if d3 >= 0.0 && d4 <= d3 {
        return len(bp);
    }
    let vc = d1 * d4 - d3 * d2;
    if vc <= 0.0 && d1 >= 0.0 && d3 <= 0.0 {
        let v = d1 / (d1 - d3);
        return len(sub(p, add(t[0], scale(ab, v))));
    }
    let cp = sub(p, t[2]);
    let d5 = dot(ab, cp);
    let d6 = dot(ac, cp);
    if d6 >= 0.0 && d5 <= d6 {
        return len(cp);
    }
    let vb = d5 * d2 - d1 * d6;
    if vb <= 0.0 && d2 >= 0.0 && d6 <= 0.0 {
        let w = d2 / (d2 - d6);
        return len(sub(p, add(t[0], scale(ac, w))));
    }
    let va = d3 * d6 - d5 * d4;
    if va <= 0.0 && (d4 - d3) >= 0.0 && (d5 - d6) >= 0.0 {
        let w = (d4 - d3) / ((d4 - d3) + (d5 - d6));
        return len(sub(p, add(t[1], scale(sub(t[2], t[1]), w))));
    }
    let denom = 1.0 / (va + vb + vc);
    let v = vb * denom;
    let w = vc * denom;
    len(sub(p, add(add(t[0], scale(ab, v)), scale(ac, w))))
}

fn sub(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}
fn add(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
}
fn scale(a: [f64; 3], s: f64) -> [f64; 3] {
    [a[0] * s, a[1] * s, a[2] * s]
}
fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}
fn len(a: [f64; 3]) -> f64 {
    (a[0] * a[0] + a[1] * a[1] + a[2] * a[2]).sqrt()
}

/// 世界函数:全部实体的三角形 + 实体归属 + 颜色。
pub struct WorldFn {
    pub tris: Vec<[[f64; 3]; 3]>,
    entity_of: Vec<u32>,
    pub names: Vec<String>,
    pub colors: Vec<[u8; 3]>,
    grid: TriGrid,
}

impl WorldFn {
    pub fn grid_bbox(&self) -> ([f64; 3], [f64; 3]) {
        self.grid.grid_bbox()
    }

    /// entities: (名字, 世界坐标三角形, 证据轨颜色)。三角形有序追加,归属按实体序号。
    pub fn build(entities: &[(String, Vec<[[f64; 3]; 3]>, [u8; 3])]) -> WorldFn {
        let mut tris: Vec<[[f64; 3]; 3]> = Vec::new();
        let mut entity_of: Vec<u32> = Vec::new();
        let mut names: Vec<String> = Vec::new();
        let mut colors: Vec<[u8; 3]> = Vec::new();
        for (name, t, color) in entities {
            let id = names.len() as u32;
            names.push(name.clone());
            colors.push(*color);
            for tri in t {
                tris.push(*tri);
                entity_of.push(id);
            }
        }
        let grid = TriGrid::build(&tris, &entity_of, 200_000);
        WorldFn { tris, entity_of, names, colors, grid }
    }

    /// 世界函数求值:p 距最近表面的距离 + 最近实体。
    pub fn eval(&self, p: [f64; 3]) -> (i32, f64) {
        let (ei, _ti, d) = self.grid.nearest(&self.tris, p);
        if ei == u32::MAX {
            (-1, f64::INFINITY)
        } else {
            (ei as i32, d)
        }
    }
}

pub struct Camera {
    pub eye: [f64; 3],
    pub target: [f64; 3],
    pub up: [f64; 3],
    pub fov_y_deg: f64,
}

pub struct Frame {
    pub width: u32,
    pub height: u32,
    pub rgb: Vec<[u8; 3]>,
    pub entity: Vec<i32>,
    pub depth: Vec<f64>,
}

const BG: [u8; 3] = [255, 255, 255];
const MAX_STEPS: u32 = 400;
const HIT_EPS: f64 = 0.02; // mm(分辨率先行;步进命中判据)
const MAX_DIST: f64 = 30_000.0;
const MIN_STEP: f64 = 0.05; // mm(防近面停滞)

fn normalize(v: [f64; 3]) -> [f64; 3] {
    let l = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt();
    if l <= 0.0 {
        [0.0, 0.0, 1.0]
    } else {
        [v[0] / l, v[1] / l, v[2] / l]
    }
}

fn cross(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}

/// 证据轨渲染:纯平色(颜色==实体,逐像素可机检)。
pub fn render(world: &WorldFn, cam: &Camera, width: u32, height: u32) -> Frame {
    let fwd = normalize([
        cam.target[0] - cam.eye[0],
        cam.target[1] - cam.eye[1],
        cam.target[2] - cam.eye[2],
    ]);
    let right = normalize(cross(fwd, normalize(cam.up)));
    let up = cross(right, fwd);
    let tan_half = (cam.fov_y_deg.to_radians() / 2.0).tan();
    let aspect = width as f64 / height as f64;

    let mut rgb = vec![BG; (width * height) as usize];
    let mut entity = vec![-1i32; (width * height) as usize];
    let mut depth = vec![f64::INFINITY; (width * height) as usize];

    // 光线-网格包围盒 slab 求交:只在 [t_enter, t_exit] 内步进(相机在外也能进入)
    let bbox = world.grid_bbox();
    let (mut t_enter, mut t_exit) = (0.0f64, f64::INFINITY);
    let mut ok = true;
    for i in 0..3 {
        let d = fwd[i];
        if d.abs() < 1e-12 {
            if cam.eye[i] < bbox.0[i] || cam.eye[i] > bbox.1[i] {
                ok = false;
            }
            continue;
        }
        let mut t0 = (bbox.0[i] - cam.eye[i]) / d;
        let mut t1 = (bbox.1[i] - cam.eye[i]) / d;
        if t0 > t1 {
            std::mem::swap(&mut t0, &mut t1);
        }
        t_enter = t_enter.max(t0);
        t_exit = t_exit.min(t1);
    }
    if !ok || t_enter > t_exit {
        return Frame { width, height, rgb, entity, depth };
    }

    for j in 0..height {
        let ndc_y = 1.0 - 2.0 * (j as f64 + 0.5) / height as f64;
        for i in 0..width {
            let ndc_x = 2.0 * (i as f64 + 0.5) / width as f64 - 1.0;
            let dir = normalize([
                fwd[0] + right[0] * ndc_x * tan_half * aspect + up[0] * ndc_y * tan_half,
                fwd[1] + right[1] * ndc_x * tan_half * aspect + up[1] * ndc_y * tan_half,
                fwd[2] + right[2] * ndc_x * tan_half * aspect + up[2] * ndc_y * tan_half,
            ]);
            // 本像素自己的 slab 区间(方向微差 ⇒ 逐像素重算进入/离开)
            let mut t_a = t_enter;
            let mut t_b = t_exit;
            let mut pix_ok = true;
            for i2 in 0..3 {
                let d = dir[i2];
                if d.abs() < 1e-12 {
                    if cam.eye[i2] < bbox.0[i2] || cam.eye[i2] > bbox.1[i2] {
                        pix_ok = false;
                    }
                    continue;
                }
                let mut t0 = (bbox.0[i2] - cam.eye[i2]) / d;
                let mut t1 = (bbox.1[i2] - cam.eye[i2]) / d;
                if t0 > t1 {
                    std::mem::swap(&mut t0, &mut t1);
                }
                t_a = t_a.max(t0);
                t_b = t_b.min(t1);
            }
            if !pix_ok || t_a > t_b {
                continue;
            }
            // 球体步进:从进入点开始(退后 1mm 余量防擦边漏检)
            let mut t = (t_a - 1.0).max(1.0);
            let mut hit: Option<(i32, f64)> = None;
            for _ in 0..MAX_STEPS {
                let p = [
                    cam.eye[0] + dir[0] * t,
                    cam.eye[1] + dir[1] * t,
                    cam.eye[2] + dir[2] * t,
                ];
                let (idx, d) = world.eval(p);
                if d < HIT_EPS {
                    hit = Some((idx, t));
                    break;
                }
                if t > t_b + 1.0 {
                    break;
                }
                t += if d > MIN_STEP { d } else { MIN_STEP };
            }
            let pix = (j * width + i) as usize;
            if let Some((idx, t)) = hit {
                entity[pix] = idx;
                depth[pix] = t;
                rgb[pix] = world.colors[idx as usize];
            }
        }
    }
    Frame { width, height, rgb, entity, depth }
}

/// 写 PPM(P6 二进制)。
pub fn write_ppm(path: &str, f: &Frame) -> std::io::Result<()> {
    use std::io::Write;
    let mut out = std::fs::File::create(path)?;
    writeln!(out, "P6\n{} {}\n255", f.width, f.height)?;
    for px in &f.rgb {
        out.write_all(px)?;
    }
    Ok(())
}
