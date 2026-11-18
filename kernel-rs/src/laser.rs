//! **激光雕刻机空间** —— 定义构造器。
//!
//! 依据:[`../../apps/laser-engraver/MODEL.md`](../../apps/laser-engraver/MODEL.md)(契约)
//! · [`../../conformance/fixtures.md`](../../conformance/fixtures.md) §9(行为库 `le-v1` 的规格)。
//!
//! ★ **框架一行没改** —— 这里只是**一份新的定义 JSON**(与"散热器 + 风扇"那轮同一套路):
//! 行为库是外置的(`le-v1`),框架只负责时间步、状态记录、判定与证据。
//!
//! ## 这份定义在框架里长什么样
//!
//! ```text
//! 成员(9):frame · head · projector · cal_target · workpiece
//!          axis_x · axis_y · axis_z · axis_a          ← 四条轴共用同一套量名与行为
//! 关系对(5):head_x · head_y · head_z · head_a(轴的运动学+观测+标定)
//!            head_work(头 × 工件:材料响应)
//! 行为(6):le.gcode_motion · le.laser_heat · le.gantry_tilt
//!          le.projector_pose · le.laser_cut · le.axis_closed_loop
//! 判据(5):accuracy_ok · drift_bounded · cal_resid_ok · resolution_ok · kerf_ok
//! ```
//!
//! ## 改机器 = 改属性
//!
//! 行程、激光功率、传动方式、细分、相机精度、有没有投影头、标定间隔、材料 —— 全是**属性**
//! ⇒ 用**装载期参数覆盖**(`params` / `variants`)就能改 ⇒ 不用重写定义。

use crate::json::Json;
use crate::jobj;

// ---- 选项 -------------------------------------------------------------------

/// 机器的选项 —— **改这些就是换一台机器**(落到属性上 ⇒ 可被装载期覆盖)。
#[derive(Clone, Debug)]
pub struct LaserOptions {
    /// X/Y/Z 行程(m)
    pub travel_x: f64,
    pub travel_y: f64,
    pub travel_z: f64,
    /// 激光功率(W)—— 头**吸收**的光功率;其它构件按"分到的份额"折算
    pub laser_power: f64,
    /// `true` = 丝杠传动;`false` = 同步带
    pub screw: bool,
    /// 有没有装校正投影头
    pub projector: bool,
    /// 每走多少毫米重标定一次(m)
    pub cal_interval: f64,
    /// 温升多少 K 也要重标定一次(K);`<= 0` ⇒ 关掉温度触发
    pub cal_temp_delta: f64,
    /// 相机观测不确定度(m,1σ)
    pub cam_sigma: f64,
    /// 步进细分
    pub microsteps: f64,
    /// 走刀速度(m/s)—— 材料模型的进给
    pub feed_rate: f64,
    pub max_steps: i64,
    pub max_substeps: i64,
}

impl Default for LaserOptions {
    /// 默认 = **精细档**:200×200×100 mm · 5 W 蓝光 · 丝杠 · 装了投影头。
    fn default() -> Self {
        LaserOptions {
            travel_x: 0.2,
            travel_y: 0.2,
            travel_z: 0.1,
            laser_power: 20.0,
            screw: true,
            projector: true,
            cal_interval: 0.05,
            cal_temp_delta: 2.0,
            cam_sigma: 1e-5,
            microsteps: 16.0,
            feed_rate: 0.25,
            // ★ 预算只是**兜底**(框架的"失败必须是有界"):真正的运行长度由请求里的
            //   `steps` 决定 ⇒ 这里给一个足够大的上限,别让人跑到一半被截断。
            max_steps: 100000,
            max_substeps: 10000000,
        }
    }
}

// ---- 常量 -------------------------------------------------------------------

/// 四条轴(顺序 = 定义里的顺序;**A 轴是旋转台**,量纲按"参考半径处的弧长"计量)。
pub const AXES: [&str; 4] = ["axis_x", "axis_y", "axis_z", "axis_a"];

/// 关系对:头 × 每条轴。
pub const AXIS_PAIRS: [(&str, &str); 4] = [
    ("head_x", "axis_x"),
    ("head_y", "axis_y"),
    ("head_z", "axis_z"),
    ("head_a", "axis_a"),
];

/// 关系对:头 × 工件(材料响应落在这里 —— 分辨率同时取决于**光学**与**材料**)。
pub const WORK_PAIR: (&str, &str) = ("head_work", "head_work");

/// 关系对:头 × 投影头(投影头测出**头自己的姿态** —— 跨成员的影响 ⇒ 落在一对上)。
///
/// ★ 为什么要有这一对:**投影头装在固定机架上,测的是"激光头歪了多少"**
/// —— 写的是头的成员变量、读的是头的成员变量 ⇒ 天然是**跨成员**的影响
/// ⇒ 框架的原生归属键就是**成员对**(不是"挂在投影头上",也不是"挂在头上")。
pub const PROJ_PAIR: (&str, &str) = ("head_proj", "head_proj");

/// A 轴的参考半径(m)—— 角度按"这个半径处的弧长"计量 ⇒ 四条轴量纲统一。
pub const A_AXIS_RADIUS: f64 = 0.05;

/// 环境的初始温度(K)。
const AMBIENT: f64 = 293.15;

/// 属性出处(指向零件目录)。
fn parts_source() -> Json {
    jobj! {
        "id" => Json::from_str("laser-engraver.parts"),
        "version" => Json::from_str("1.0"),
    }
}

/// 行为出处(指向行为库 `le-v1`)。
fn le_source() -> Json {
    jobj! {
        "id" => Json::from_str("laser-engraver.le-v1"),
        "version" => Json::from_str("1.0"),
    }
}

fn dim_json(dim: Option<&str>) -> Json {
    match dim {
        Some(text) => Json::from_str(text),
        None => Json::Null,
    }
}

/// 一个属性(只读;带出处)。
fn attr(dim: Option<&str>, value: Json) -> Json {
    jobj! {
        "dim" => dim_json(dim),
        "value" => value,
        "source" => parts_source(),
    }
}

/// 一个成员变量(会随步变化;**写者唯一**)。
fn var(dim: Option<&str>, value: f64) -> Json {
    jobj! {
        "dim" => dim_json(dim),
        "value" => Json::from_f64(value),
    }
}

/// 读集 / 写集(量的名字 + 归属模式)。
fn quantities(items: &[(&str, &str)]) -> Json {
    Json::Arr(
        items
            .iter()
            .map(|(name, mode)| {
                jobj! {
                    "name" => Json::from_str(name),
                    "mode" => Json::from_str(mode),
                }
            })
            .collect(),
    )
}

/// 关系对的归属键。
fn pair_owner(a: &str, b: &str, id: &str) -> Json {
    jobj! {
        "pair" => Json::Arr(vec![Json::from_str(a), Json::from_str(b)]),
        "id" => Json::from_str(id),
    }
}

/// 往一个键值表里放一项(同键覆盖,否则追加)。
fn put(table: &mut Vec<(String, Json)>, key: &str, value: Json) {
    for item in table.iter_mut() {
        if item.0 == key {
            item.1 = value;
            return;
        }
    }
    table.push((key.to_string(), value));
}

// ---- 机器的"零件参数"(属性) -------------------------------------------------

/// 传动方案的参数(丝杠 / 同步带)。
struct Drive {
    lead: f64,
    backlash: f64,
    pitch_ppm: f64,
    thermal: f64,
    compliance: f64,
    max_speed: f64,
    max_accel: f64,
    motion: &'static str,
}

fn drive(screw: bool) -> Drive {
    if screw {
        // T8 四头梯形丝杠(导程 8 mm/rev)+ 抗间隙螺母
        Drive {
            lead: 0.008,
            backlash: 5e-5,
            pitch_ppm: 100.0,
            thermal: 1.15e-5,
            compliance: 4e-6,
            max_speed: 0.3,
            max_accel: 2.0,
            motion: "lead_screw",
        }
    } else {
        // GT2-16T 同步带(32 mm/rev):带会拉伸 ⇒ 导程误差大得多
        Drive {
            lead: 0.032,
            backlash: 1.5e-4,
            pitch_ppm: 400.0,
            thermal: 2.3e-5,
            compliance: 2e-6,
            max_speed: 0.3,
            max_accel: 1.0,
            motion: "belt",
        }
    }
}

/// 机器级的参数(在**每个**构件上各留一份 —— 集中热源/机器级代理模型的代价;
/// 见 MODEL.md §7 的取舍记账)。
struct Machine {
    ambient: f64,
    span: f64,
    /// 头吸收的光功率(W)—— 用户的旋钮
    power: f64,
    /// 头以外各构件分到的功率份额
    projector_installed: bool,
    proj_sigma: f64,
    pose_err: f64,
    pattern_pitch: f64,
    feature_res: f64,
    frame_drift_ppm: f64,
    /// 投影头的**角度**装配误差(rad)—— 投影头自己也不准
    proj_tilt_bias: f64,
    /// 投影头的角度漂移(rad/K)—— 跟着机架热膨胀
    proj_tilt_drift: f64,
    tilt_coef: f64,
    cam_sigma: f64,
    beam_dia: f64,
    wavelength: f64,
    focal_len: f64,
    duty: f64,
    feed_rate: f64,
    thermal_res_head: f64,
    thermal_tau_head: f64,
    absorbance: f64,
    thickness: f64,
    engrave_energy: f64,
    cut_energy: f64,
    kerf_factor: f64,
    cut_force: f64,
    holding_torque: f64,
    tilt_coupling: f64,
    microsteps: f64,
}

fn machine(options: &LaserOptions) -> Machine {
    Machine {
        ambient: AMBIENT,
        // 机架跨度(投影图案随机架热膨胀漂移时的参考长度)
        span: options.travel_x.max(options.travel_y),
        power: options.laser_power,
        projector_installed: options.projector,
        // 投影头测**角度**的精度(σ,rad):一套标定良好的 DLT/ArUco 姿态解算 ≈ 0.002°。
        proj_sigma: 3e-5,
        pose_err: 5e-5,
        pattern_pitch: 0.01,
        feature_res: 2e-4,
        frame_drift_ppm: 23.0,
        // 投影头自己的测量误差:装配偏 2e-5 rad(≈0.001°)+ 随机架热膨胀漂 3e-6 rad/K
        proj_tilt_bias: 2e-5,
        proj_tilt_drift: 3e-6,
        // 机架热倾斜:30 K 温升 ⇒ 0.9 mrad(0.05°)
        //   ⇒ 头在 150 mm 高处 ⇒ 落点横向偏 0.135 mm ⇒ **单靠机械吃不掉** ⇒ 必须闭环。
        tilt_coef: 3e-5,
        cam_sigma: options.cam_sigma,
        // ★ **默认光学档:1064 nm 光纤 + F#4 焦镜(f=106.4 mm)**
        //   零件目录里的标称焦点光斑 = **0.05 mm** ⇒ 线宽能进 0.1 mm。
        //   (355 nm DPSS + f=80 mm 那档的标称光斑是 0.15 mm ⇒ 线宽进不了 0.1 mm,
        //    见 `variants/optics-355.json`。)
        beam_dia: 5e-5,
        wavelength: 1064e-9,
        focal_len: 0.1064,
        duty: 1.0,
        feed_rate: options.feed_rate,
        // 头的热阻/时间常数:20 W 水冷头 ⇒ 稳态温升 ≈ 30 K
        thermal_res_head: 1.5,
        thermal_tau_head: 30.0,
        // 机架/投影头:拿到的是**漏出来的**那部分功率(8% / 2%),
        // 热阻按"想要的稳态温升"反推(机架 ≈ 10 K、投影头 ≈ 8 K)⇒
        // ★ 这是**代理模型**:真实的机架温升来自电机与废热,这里用"份额 × 热阻"等效。
        // 椴木胶合板
        absorbance: 0.35,
        thickness: 0.003,
        engrave_energy: 3.0e5,
        cut_energy: 1.9e6,
        kerf_factor: 1.6,
        cut_force: 2.0,
        holding_torque: 0.363,
        // 机架倾斜造成的等效侧向位移高度(米)
        tilt_coupling: 0.15,
        microsteps: options.microsteps,
    }
}

// ---- 定义 -------------------------------------------------------------------

/// **激光雕刻机空间**的定义(五段)。
pub fn laser_engraver_definition(options: &LaserOptions) -> Json {
    let m = machine(options);
    let d = drive(options.screw);

    let mut members: Vec<Json> = Vec::new();
    let mut attributes: Vec<Json> = Vec::new();

    // ---- 四条轴 -------------------------------------------------------------
    for axis in AXES.iter() {
        let is_rotary = *axis == "axis_a";
        let travel = match *axis {
            "axis_x" => options.travel_x,
            "axis_y" => options.travel_y,
            "axis_z" => options.travel_z,
            _ => 2.0 * std::f64::consts::PI * A_AXIS_RADIUS,
        };
        let (motion, lead) = if is_rotary {
            ("rotary_screw", 0.008)
        } else {
            (d.motion, d.lead)
        };
        members.push(jobj! {
            "id" => Json::from_str(axis),
            "pose" => jobj! {
                "position" => Json::Arr(vec![
                    Json::from_f64(0.0), Json::from_f64(0.0), Json::from_f64(0.0),
                ]),
            },
            "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
            "groups" => Json::Arr(vec![Json::from_str("axis")]),
            "vars" => jobj! {
                "pos_target" => var(Some("m"), 0.0),
                "cmd_vel" => var(Some("m/s"), 0.0),
                "prog_index" => var(None, 0.0),
            },
            "attrs" => jobj! {
                "part_role" => attr(None, Json::from_str("axis")),
                "travel" => attr(Some("m"), Json::from_f64(travel)),
                "lead" => attr(Some("m"), Json::from_f64(lead)),
                "steps_per_rev" => attr(None, Json::from_f64(200.0)),
                "microsteps" => attr(None, Json::from_f64(m.microsteps)),
                "backlash" => attr(Some("m"), Json::from_f64(d.backlash)),
                "pitch_err_ppm" => attr(None, Json::from_f64(d.pitch_ppm)),
                "thermal_coeff" => attr(None, Json::from_f64(d.thermal)),
                "axial_compliance" => attr(Some("m/N"), Json::from_f64(d.compliance)),
                "cut_force" => attr(Some("N"), Json::from_f64(m.cut_force)),
                "holding_torque" => attr(None, Json::from_f64(m.holding_torque)),
                "max_speed" => attr(Some("m/s"), Json::from_f64(d.max_speed)),
                "max_accel" => attr(Some("m/s^2"), Json::from_f64(d.max_accel)),
                "motion" => attr(None, Json::from_str(motion)),
                "tilt_coupling" => attr(None, Json::from_f64(m.tilt_coupling)),
            },
        });
    }

    // ---- 机架 ---------------------------------------------------------------
    members.push(jobj! {
        "id" => Json::from_str("frame"),
        "pose" => jobj! {
            "position" => Json::Arr(vec![
                Json::from_f64(0.0), Json::from_f64(0.0), Json::from_f64(0.0),
            ]),
        },
        "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
        "groups" => Json::Arr(vec![Json::from_str("machine")]),
        "vars" => jobj! { },
        "attrs" => jobj! {
            "part_role" => attr(None, Json::from_str("frame")),
            "profile" => attr(None, Json::from_str("4040-6063")),
            "frame_material" => attr(None, Json::from_str("aluminum_6063")),
            "thermal_coeff" => attr(None, Json::from_f64(23e-6)),
        },
    });

    // ---- 激光头(模块 + 镜头 + 气嘴 + 相机) ---------------------------------
    members.push(jobj! {
        "id" => Json::from_str("head"),
        "pose" => jobj! {
            "position" => Json::Arr(vec![
                Json::from_f64(0.0), Json::from_f64(0.0), Json::from_f64(0.0),
            ]),
        },
        "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
        "groups" => Json::Arr(vec![Json::from_str("machine")]),
        "vars" => jobj! {
            "head_temp" => var(Some("K"), AMBIENT),
            "tilt_x" => var(None, 0.0),
            "tilt_y" => var(None, 0.0),
            "tilt_meas_x" => var(None, 0.0),
            "tilt_meas_y" => var(None, 0.0),
            "beam_power" => var(Some("W"), 0.0),
        },
        "attrs" => jobj! {
            "part_role" => attr(None, Json::from_str("head")),
            "laser_power" => attr(Some("W"), Json::from_f64(m.power)),
            "duty" => attr(None, Json::from_f64(m.duty)),
            "wavelength" => attr(Some("m"), Json::from_f64(m.wavelength)),
            "beam_dia" => attr(Some("m"), Json::from_f64(m.beam_dia)),
            "focal_len" => attr(Some("m"), Json::from_f64(m.focal_len)),
            "cam_sigma" => attr(Some("m"), Json::from_f64(m.cam_sigma)),
            "cam_fov" => attr(Some("m"), Json::from_f64(0.05)),
            "feed_rate" => attr(Some("m/s"), Json::from_f64(m.feed_rate)),
            // 热降额:超过 320 K 开始降额,30 K 降到 0(真实激光源的行为)
            "derate_start" => attr(Some("K"), Json::from_f64(335.0)),
            "derate_span" => attr(Some("K"), Json::from_f64(30.0)),
        },
    });

    // ---- 校正投影头(装在固定机架上) -----------------------------------------
    members.push(jobj! {
        "id" => Json::from_str("projector"),
        "pose" => jobj! {
            "position" => Json::Arr(vec![
                Json::from_f64(0.0), Json::from_f64(0.0), Json::from_f64(0.2),
            ]),
        },
        "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
        "groups" => Json::Arr(vec![Json::from_str("machine")]),
        "vars" => jobj! { },
        "attrs" => jobj! {
            "part_role" => attr(None, Json::from_str("projector")),
            "proj_installed" => attr(None, Json::from_f64(if m.projector_installed { 1.0 } else { 0.0 })),
            "pattern_pitch" => attr(Some("m"), Json::from_f64(m.pattern_pitch)),
            "feature_res" => attr(Some("m"), Json::from_f64(m.feature_res)),
            "pose_err" => attr(Some("m"), Json::from_f64(m.pose_err)),
            "proj_sigma" => attr(None, Json::from_f64(m.proj_sigma)),
            "frame_drift_ppm" => attr(None, Json::from_f64(m.frame_drift_ppm)),
            // ★ 投影头**自己的**测量误差(第二阶误差源):
            //   `proj_tilt_bias` = 投影头的角度装配误差(rad);`proj_tilt_drift` = 随机架热膨胀的
            //   角度漂移(rad/K)⇒ 机器"知道自己歪了多少"这件事本身是有误差的。
            //   ⚠ 量纲:框架的词表里**没有弧度** ⇒ 这两个量按**无量纲**记(数值按 SI 写)。
            "proj_tilt_bias" => attr(None, Json::from_f64(m.proj_tilt_bias)),
            "proj_tilt_drift" => attr(None, Json::from_f64(m.proj_tilt_drift)),
        },
    });

    // ---- 固定靶标(床面上的 ArUco / 棋盘格) ----------------------------------
    members.push(jobj! {
        "id" => Json::from_str("cal_target"),
        "pose" => jobj! {
            "position" => Json::Arr(vec![
                Json::from_f64(0.0), Json::from_f64(0.0), Json::from_f64(0.0),
            ]),
        },
        "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
        "groups" => Json::Arr(vec![Json::from_str("machine")]),
        "vars" => jobj! { },
        "attrs" => jobj! {
            "part_role" => attr(None, Json::from_str("target")),
            "fiducial_size" => attr(Some("m"), Json::from_f64(0.05)),
            "target_x" => attr(Some("m"), Json::from_f64(0.0)),
            "target_y" => attr(Some("m"), Json::from_f64(0.0)),
            "target_z" => attr(Some("m"), Json::from_f64(0.0)),
        },
    });

    // ---- 工件 ---------------------------------------------------------------
    members.push(jobj! {
        "id" => Json::from_str("workpiece"),
        "pose" => jobj! {
            "position" => Json::Arr(vec![
                Json::from_f64(0.0), Json::from_f64(0.0), Json::from_f64(0.0),
            ]),
        },
        "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
        "groups" => Json::Arr(vec![Json::from_str("machine")]),
        "vars" => jobj! { },
        "attrs" => jobj! {
            "part_role" => attr(None, Json::from_str("workpiece")),
            "material" => attr(None, Json::from_str("birch_plywood")),
            "absorbance" => attr(None, Json::from_f64(m.absorbance)),
            "thickness" => attr(Some("m"), Json::from_f64(m.thickness)),
            "engrave_energy" => attr(Some("J/m^2"), Json::from_f64(m.engrave_energy)),
            "cut_energy" => attr(Some("J/m^2"), Json::from_f64(m.cut_energy)),
            "kerf_factor" => attr(None, Json::from_f64(m.kerf_factor)),
        },
    });

    // ---- 机器级属性:挂在**头**上(机器的"主控/配置载体") --------------------
    //
    // ★ 为什么集中在头上:框架的依赖图按**(量名, 归属模式)**建边,
    //   同层的两个行为读写集不能相交(含读读相交)⇒
    //   同一个属性名只能被**同一层**的行为读 ⇒ 机器级属性由**一个**成员承载。
    //   头是自然的载体(它同时带着相机与激光源)。
    {
        let head_member = members
            .iter_mut()
            .find(|member| member.get("id").and_then(|id| id.as_str()) == Some("head"))
            .expect("头成员在");
        let attrs = head_member
            .get("attrs")
            .and_then(|attrs| attrs.as_obj().cloned())
            .unwrap_or_default();
        let mut attrs = attrs;
        let extra: Vec<(String, Json)> = vec![
            ("laser_power".to_string(), attr(Some("W"), Json::from_f64(m.power))),
            ("duty".to_string(), attr(None, Json::from_f64(m.duty))),
            ("ambient_temp".to_string(), attr(Some("K"), Json::from_f64(m.ambient))),
            ("thermal_res".to_string(), attr(None, Json::from_f64(m.thermal_res_head))),
            ("thermal_tau".to_string(), attr(Some("s"), Json::from_f64(m.thermal_tau_head))),
            ("tilt_coef".to_string(), attr(None, Json::from_f64(m.tilt_coef))),
            ("span".to_string(), attr(Some("m"), Json::from_f64(m.span))),
        ];
        for (key, value) in extra {
            put(&mut attrs, &key, value);
        }
        head_member.set("attrs", Json::Obj(attrs));
    }

    // ---- 关系对上的量 -------------------------------------------------------
    // 轴对:运动学 + 观测 + 标定(状态挂在这儿 —— 见 MODEL.md §0 C5)
    let axis_pair_vars: [(&str, Option<&str>); 17] = [
        ("pos_act", Some("m")),
        ("pos_prev", Some("m")),
        ("backlash_err", Some("m")),
        ("pitch_err", Some("m")),
        ("thermal_err", Some("m")),
        ("defl_err", Some("m")),
        ("lost_err", Some("m")),
        ("tilt_err", Some("m")),
        ("err_total", Some("m")),
        ("err_abs", Some("m")),
        ("cam_obs", Some("m")),
        ("cal_corr", Some("m")),
        ("cal_new", Some("m")),
        ("cal_resid", Some("m")),
        ("cal_dist", Some("m")),
        ("dir_state", None),
        // ★ **上次标定时的头温**(K)—— 标定的**温度触发**要记住它。
        //   初值 = 环境温度 ⇒ 第一步不会误触发(否则会把"换向瞬间的失动量瞬态"
        //   当成固定偏置记进校正量,之后一直带着它 ⇒ 误差再也回不去)。
        ("cal_temp", Some("K")),
    ];
    for (pair_id, axis) in AXIS_PAIRS.iter() {
        let owner = pair_owner(axis, "head", pair_id);
        // 对级变量挂在**轴**这一侧的 vars 里(声明期指定归属键)
        let axis_member = members
            .iter_mut()
            .find(|member| {
                member.get("id").and_then(|id| id.as_str()) == Some(*axis)
            })
            .expect("轴成员都在");
        let mut vars = axis_member.get("vars").and_then(|v| v.as_obj().cloned()).unwrap_or_default();
        for (name, dim) in axis_pair_vars.iter() {
            put(
                &mut vars,
                name,
                jobj! {
                    "dim" => dim_json(*dim),
                    // `cal_temp` 的初值是环境温度(其余量是 0)
                    "value" => Json::from_f64(if *name == "cal_temp" { AMBIENT } else { 0.0 }),
                    "owner" => owner.clone(),
                },
            );
        }
        axis_member.set("vars", Json::Obj(vars));

        // 对级属性:角色(给作用域谓词用)+ 标定间隔
        attributes.push(jobj! {
            "name" => Json::from_str("axis_role"),
            "owner" => owner.clone(),
            "dim" => Json::Null,
            "value" => Json::from_str("axis"),
            "source" => le_source(),
        });
        attributes.push(jobj! {
            "name" => Json::from_str("cal_interval"),
            "owner" => owner.clone(),
            "dim" => Json::from_str("m"),
            "value" => Json::from_f64(options.cal_interval),
            "source" => le_source(),
        });
        // ★ **温升触发**:温升超过这个值(K)也要重标一次(机器停下来也在发热 ⇒ 只按距离
        //   触发不够)。`<= 0` ⇒ 关掉温度触发(开环对照用)。
        attributes.push(jobj! {
            "name" => Json::from_str("cal_temp_delta"),
            "owner" => owner.clone(),
            "dim" => Json::from_str("K"),
            "value" => Json::from_f64(options.cal_temp_delta),
            "source" => le_source(),
        });
    }

    // 头 × 工件:材料响应(分辨率同时取决于光学与材料 ⇒ 落在这一对上)
    {
        let owner = pair_owner("head", "workpiece", WORK_PAIR.0);
        let head_member = members
            .iter_mut()
            .find(|member| {
                member.get("id").and_then(|id| id.as_str()) == Some("head")
            })
            .expect("头成员在");
        let mut vars = head_member.get("vars").and_then(|v| v.as_obj().cloned()).unwrap_or_default();
        for (name, dim) in [
            ("energy_density", Some("J/m^2")),
            ("engrave_res", Some("m")),
            ("kerf", Some("m")),
            ("mark_depth", Some("m")),
        ] {
            put(
                &mut vars,
                name,
                jobj! {
                    "dim" => dim_json(dim),
                    "value" => Json::from_f64(0.0),
                    "owner" => owner.clone(),
                },
            );
        }
        head_member.set("vars", Json::Obj(vars));
        attributes.push(jobj! {
            "name" => Json::from_str("work_role"),
            "owner" => owner,
            "dim" => Json::Null,
            "value" => Json::from_str("work"),
            "source" => le_source(),
        });
    }

    // 头 × 投影头:投影头测出**头自己的姿态**
    // ⇒ 跨成员的影响 ⇒ 落在这一对(pair 级角色属性给作用域谓词用)。
    {
        let owner = pair_owner("head", "projector", PROJ_PAIR.0);
        attributes.push(jobj! {
            "name" => Json::from_str("proj_pair_role"),
            "owner" => owner,
            "dim" => Json::Null,
            "value" => Json::from_str("head_projector"),
            "source" => le_source(),
        });
    }

    // ---- 函数 ---------------------------------------------------------------
    // ★ **刀路按"行程的比例"给**(0…1)⇒ 换行程(20 cm ↔ 50 cm)不用改刀路,
    //   行为 `le.gcode_motion` 按该轴自己的 `travel` 属性换算成绝对位置。
    //   (这是"改机器只改属性"的关键一环:刀路是**相对**的。)
    let program = jobj! {
        "x" => Json::Arr(vec![
            Json::from_f64(0.10),
            Json::from_f64(0.90),
            Json::from_f64(0.10),
            Json::from_f64(0.90),
        ]),
        "y" => Json::Arr(vec![
            Json::from_f64(0.05),
            Json::from_f64(0.05),
            Json::from_f64(0.95),
            Json::from_f64(0.95),
        ]),
        "z" => Json::Arr(vec![
            Json::from_f64(0.02),
            Json::from_f64(0.12),
            Json::from_f64(0.02),
        ]),
        // ★ A 轴(旋转台):在 30% ↔ 70% 之间来回转 —— **不回到行程端点**
        //   (顶在限位上时机器没法校正,那是另一个场景,不该混进精度对比)。
        "a" => Json::Arr(vec![
            Json::from_f64(0.30),
            Json::from_f64(0.70),
            Json::from_f64(0.30),
        ]),
    };

    let functions = vec![
        // ① 轨迹生成(梯形速度剖面;路点装在 params 里 ⇒ 换刀路不用改行为库)
        jobj! {
            "id" => Json::from_str("gcode_motion"),
            "impl" => jobj! {
                "id" => Json::from_str("le.gcode_motion"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("member"),
                "predicate" => jobj! {
                    "op" => Json::from_str("in_group"),
                    "group" => Json::from_str("axis"),
                },
            },
            "reads" => quantities(&[
                ("pos_target", "member"),
                ("cmd_vel", "member"),
                ("prog_index", "member"),
                ("max_speed", "member"),
                ("max_accel", "member"),
                ("lead", "member"),
                ("steps_per_rev", "member"),
                ("microsteps", "member"),
                // ★ `travel`:路点比例 → 绝对位置的换算因子(换行程不用改刀路)
                ("travel", "member"),
            ]),
            "writes" => quantities(&[
                ("pos_target", "member"),
                ("cmd_vel", "member"),
                ("prog_index", "member"),
            ]),
            "time_scope" => Json::from_str("always"),
            "params" => jobj! { "program" => program },
            "failure_policy" => Json::from_str("abort"),
        },
        // ② 热状态(一阶滞后)—— **一个热节点**
        //
        // ★ **为什么只有头这一个热节点**:框架的依赖图要求"同层的两个行为读写集不相交"
        //   (含**读读相交**)⇒ 头/机架/投影头三份热声明只要读同一个属性名就必然撞层。
        //   ⇒ 用**集中热源代理模型**:全机共用头的温度节点,机架与投影头的温升
        //   用等效热阻折进同一个节点(MODEL.md §7 的取舍 T3)。
        //   ★ 头的温度同时驱动:丝杠热伸长(经轴的 `thermal_coeff`)· 机架倾斜(经 `tilt_coef`)
        //   · 投影头自身的漂移(经 `proj_tilt_drift`)。
        laser_heat_decl("laser_heat", "head", "head_temp", true),
        // ③ 机架热倾斜(真值)—— 写的是**头**的变量 ⇒ 作用域就是头
        jobj! {
            "id" => Json::from_str("gantry_tilt"),
            "impl" => jobj! {
                "id" => Json::from_str("le.gantry_tilt"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("member"),
                "predicate" => jobj! {
                    "op" => Json::from_str("eq"),
                    "read" => jobj! {
                        "name" => Json::from_str("part_role"),
                        "mode" => Json::from_str("member"),
                    },
                    "value" => Json::from_str("head"),
                },
            },
            "reads" => quantities(&[
                ("part_role", "member"),
                ("head_temp", "member"),
                ("ambient_temp", "member"),
                ("tilt_coef", "member"),
            ]),
            "writes" => quantities(&[
                ("tilt_x", "member"),
                ("tilt_y", "member"),
            ]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        // ④ 投影头测姿态(没装 ⇒ 姿态未知)
        // ★ **成员对作用域**(头 × 投影头):投影头读头的倾斜、把自己的测量**写回头上**
        //   ⇒ 跨成员的影响 ⇒ 落在成员对上(框架的原生归属键)。
        jobj! {
            "id" => Json::from_str("projector_pose"),
            "impl" => jobj! {
                "id" => Json::from_str("le.projector_pose"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("pair"),
                "predicate" => jobj! {
                    "op" => Json::from_str("eq"),
                    "read" => jobj! {
                        "name" => Json::from_str("proj_pair_role"),
                        "mode" => Json::from_str("pair"),
                    },
                    "value" => Json::from_str("head_projector"),
                },
            },
            "reads" => quantities(&[
                ("proj_pair_role", "pair"),
                ("part_role", "member"),
                ("tilt_x", "member"),
                ("tilt_y", "member"),
                ("head_temp", "member"),
                ("proj_installed", "member"),
                ("proj_sigma", "member"),
                ("proj_tilt_bias", "member"),
                ("proj_tilt_drift", "member"),
                ("ambient_temp", "member"),
                ("span", "member"),
            ]),
            "writes" => quantities(&[
                ("tilt_meas_x", "member"),
                ("tilt_meas_y", "member"),
            ]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        // ⑤ 材料响应(头 × 工件 —— 分辨率同时取决于光学与材料)
        jobj! {
            "id" => Json::from_str("laser_cut"),
            "impl" => jobj! {
                "id" => Json::from_str("le.laser_cut"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("pair"),
                "predicate" => jobj! {
                    "op" => Json::from_str("eq"),
                    "read" => jobj! {
                        "name" => Json::from_str("work_role"),
                        "mode" => Json::from_str("pair"),
                    },
                    "value" => Json::from_str("work"),
                },
            },
            "reads" => quantities(&[
                ("work_role", "pair"),
                ("beam_power", "member"),
                ("beam_dia", "member"),
                ("feed_rate", "member"),
                ("absorbance", "member"),
                ("thickness", "member"),
                ("engrave_energy", "member"),
                ("cut_energy", "member"),
                ("kerf_factor", "member"),
            ]),
            "writes" => quantities(&[
                ("energy_density", "pair"),
                ("engrave_res", "pair"),
                ("kerf", "pair"),
                ("mark_depth", "pair"),
            ]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        // ⑥ ★ 轴的闭环(运动 + 相机观测 + 标定)—— 折成一个函数是因为
        //    框架的依赖图**必须无环**:物理反馈圈在同一个空间里必然成环
        //    ⇒ 函数内部做**一步延迟**(校正用上一轮的值)。
        jobj! {
            "id" => Json::from_str("axis_closed_loop"),
            "impl" => jobj! {
                "id" => Json::from_str("le.axis_closed_loop"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("pair"),
                "predicate" => jobj! {
                    "op" => Json::from_str("eq"),
                    "read" => jobj! {
                        "name" => Json::from_str("axis_role"),
                        "mode" => Json::from_str("pair"),
                    },
                    "value" => Json::from_str("axis"),
                },
            },
            "reads" => quantities(&[
                ("axis_role", "pair"),
                ("pos_act", "pair"),
                ("backlash_err", "pair"),
                ("lost_err", "pair"),
                ("cal_corr", "pair"),
                ("cal_dist", "pair"),
                ("dir_state", "pair"),
                ("cal_interval", "pair"),
                ("cal_temp_delta", "pair"),
                ("cal_temp", "pair"),
                ("part_role", "member"),
                ("pos_target", "member"),
                ("cmd_vel", "member"),
                ("head_temp", "member"),
                ("tilt_x", "member"),
                ("tilt_meas_x", "member"),
                ("ambient_temp", "member"),
                ("cam_sigma", "member"),
                ("lead", "member"),
                ("steps_per_rev", "member"),
                ("microsteps", "member"),
                ("backlash", "member"),
                ("pitch_err_ppm", "member"),
                ("thermal_coeff", "member"),
                ("axial_compliance", "member"),
                ("cut_force", "member"),
                ("holding_torque", "member"),
                ("tilt_coupling", "member"),
                ("travel", "member"),
            ]),
            "writes" => quantities(&[
                ("pos_act", "pair"),
                ("pos_prev", "pair"),
                ("backlash_err", "pair"),
                ("pitch_err", "pair"),
                ("thermal_err", "pair"),
                ("defl_err", "pair"),
                ("lost_err", "pair"),
                ("tilt_err", "pair"),
                ("err_total", "pair"),
                ("err_abs", "pair"),
                ("cam_obs", "pair"),
                ("cal_corr", "pair"),
                ("cal_new", "pair"),
                ("cal_resid", "pair"),
                ("cal_dist", "pair"),
                ("dir_state", "pair"),
                ("cal_temp", "pair"),
            ]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
    ];

    // ---- 判据 ---------------------------------------------------------------
    let criteria = vec![
        criterion("accuracy_ok", "err_total", "final", "last", 1e-4),
        criterion("drift_bounded", "err_abs", "full", "max", 1e-4),
        criterion("cal_resid_ok", "cal_resid", "full", "max", 5e-5),
        criterion("resolution_ok", "engrave_res", "final", "last", 1e-4),
        criterion("kerf_ok", "kerf", "final", "last", 3e-4),
        // ★ **诊断判据**:误差由哪几项构成(失动量 / 导程 / 热 / 挠曲 / 倾斜)。
        //   阈值给得很大 ⇒ 它不做"合格与否"的判断,只把各项的**窗口**取出来看。
        //   (读集里列了全部误差项 ⇒ `state_records` 探针能逐项回放。)
        jobj! {
            "id" => Json::from_str("err_decomp"),
            "impl" => jobj! {
                "id" => Json::from_str("le.abs_criterion"),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantities(&[
                ("backlash_err", "pair"),
                ("pitch_err", "pair"),
                ("thermal_err", "pair"),
                ("defl_err", "pair"),
                ("tilt_err", "pair"),
                ("lost_err", "pair"),
            ]),
            "window" => jobj! { "kind" => Json::from_str("full") },
            "agg" => Json::from_str("max"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => Json::from_f64(1.0),
                    "dim" => Json::from_str("m"),
                },
            },
        },
    ];

    // ---- 设置 ---------------------------------------------------------------
    let settings = jobj! {
        "frame" => jobj! {
            "name" => Json::from_str("laser_machine"),
            "units" => jobj! { "length" => Json::from_str("m") },
        },
        "env_assumptions" => Json::Arr(vec![jobj! { "id" => Json::from_str("inertial") }]),
        // ★ `to` 给得很大:这份定义要能被任何长度的运行直接使用
        //   (导出工具会按请求的步数把时间轴收窄;直接用定义跑用例时不用改)。
        "step_requests" => Json::Arr(vec![jobj! {
            "from" => Json::from_f64(0.0),
            "to" => Json::from_f64(1.0e9),
            "max_step" => Json::from_f64(0.002),
            "reason" => Json::from_str("轴的闭环与热模型都要细步长"),
        }]),
        "budget" => jobj! {
            "max_steps" => Json::from_i64(options.max_steps),
            "max_substeps" => Json::from_i64(options.max_substeps),
        },
        "record_policy" => jobj! {
            "mode" => Json::from_str("full"),
            "block_size" => Json::from_i64(16),
        },
        "read_ledger" => jobj! { "max_entries" => Json::from_i64(32) },
        "seed" => Json::from_i64(20261114),
        "parallel" => jobj! { "units" => Json::from_i64(1) },
    };

    jobj! {
        "members" => Json::Arr(members),
        "functions" => Json::Arr(functions),
        "attributes" => Json::Arr(attributes),
        "criteria" => Json::Arr(criteria),
        "settings" => settings,
    }
}

/// 一份 `le.laser_heat` 的**声明** —— 同一个行为,不同的作用域与读写集。
///
/// ★ 为什么同一个行为要三份声明(而不是一份 `in_group("machine")`):
/// 框架的写侧对账要求"声明写 X ⇒ 每个作用对象都真的拥有 X"。
/// 头 / 机架 / 投影头**各有各的温度变量** ⇒ 一份声明的写集不可能同时被三者拥有
/// ⇒ 拆成三份声明,每份只写自己那个成员自己的温度量。
/// 行为本身(`le.laser_heat`)**不认零件** —— 它只认"写集里有哪些温度量"。
///
/// * `temp` —— 这份声明负责的那个温度量(`head_temp` / `projector_temp` / `frame_temp`);
/// * `with_beam` —— 是否同时写 `beam_power`(只有头有光功率)。
fn laser_heat_decl(id: &str, role: &str, temp: &str, with_beam: bool) -> Json {
    let mut reads: Vec<(&str, &str)> = vec![
        ("part_role", "member"),
        ("laser_power", "member"),
        ("duty", "member"),
        ("thermal_res", "member"),
        ("thermal_tau", "member"),
        ("ambient_temp", "member"),
        (temp, "member"),
    ];
    let mut writes: Vec<(&str, &str)> = vec![(temp, "member")];
    if with_beam {
        // 降额参数只有头有(降额的是**光源**本身)
        reads.push(("derate_start", "member"));
        reads.push(("derate_span", "member"));
        writes.push(("beam_power", "member"));
    }
    jobj! {
        "id" => Json::from_str(id),
        "impl" => jobj! {
            "id" => Json::from_str("le.laser_heat"),
            "version" => Json::from_str("1.0"),
        },
        "scope" => jobj! {
            "kind" => Json::from_str("member"),
            "predicate" => jobj! {
                "op" => Json::from_str("eq"),
                "read" => jobj! {
                    "name" => Json::from_str("part_role"),
                    "mode" => Json::from_str("member"),
                },
                "value" => Json::from_str(role),
            },
        },
        "reads" => quantities(&reads),
        "writes" => quantities(&writes),
        "time_scope" => Json::from_str("always"),
        "failure_policy" => Json::from_str("abort"),
    }
}

/// 一条判据(绝对值上限口径 —— `le.abs_criterion`)。
fn criterion(id: &str, quantity: &str, window: &str, agg: &str, threshold: f64) -> Json {    jobj! {
        "id" => Json::from_str(id),
        "impl" => jobj! {
            "id" => Json::from_str("le.abs_criterion"),
            "version" => Json::from_str("1.0"),
        },
        "reads" => quantities(&[(quantity, "pair")]),
        "window" => jobj! { "kind" => Json::from_str(window) },
        "agg" => Json::from_str(agg),
        "params" => jobj! {
            "threshold" => jobj! {
                "value" => Json::from_f64(threshold),
                "dim" => Json::from_str("m"),
            },
        },
    }
}
