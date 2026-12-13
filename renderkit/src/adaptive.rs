//! **G7 · 自适应采样** —— 按**逐像素方差**分配样本预算。
//!
//! ## 为什么需要它
//!
//! 均匀采样把**同样的样本数**发给每个像素 ⇒ 画面里平坦的地方(占绝大多数)
//!   浪费样本,真正有噪声的地方(边缘、高光、间接光)却不够 ⇒
//!   要么噪,要么慢。
//!
//! ## 分配规则(★ 必须可复现)
//!
//! 1. **探测**(probe):先渲 `probe_passes` 遍(**每个像素都采样**)⇒
//!    逐像素拿到**样本数**与**方差**(亮度的一阶/二阶矩)。
//! 2. **尺度**:取方差分布的 **95 分位**作尺度 `s`
//!    (不用最大值 ⇒ 免得一个火像素把整幅图的尺度抬上去)。
//! 3. **分配**:`k_i = clamp(min + round((max − min) × min(σ_i / s, 1)), min, max)`
//!    —— 方差越大 ⇒ 样本越多;**规则只依赖实测方差与固定常数**
//!    ⇒ **同样的输入 ⇒ 同样的分配**(可复现 ⇒ 可机检)。
//! 4. **下限**:样本数不得低于 `probe_passes`(已经花掉的探测样本不能收回)
//!    也不得低于 `min_samples`。
//!
//! ★ **确定性**:分配里没有随机数、没有线程数、没有完成顺序
//!   ⇒ 同线程数与不同线程数的分配**逐字节相同**。

/// 自适应采样的参数。
#[derive(Clone, Copy, Debug)]
pub struct AdaptiveParams {
    /// 每个像素的**样本上限**(= 均匀采样的遍数 ⇒ 两者的样本数可直接比)。
    pub max_samples: u32,
    /// 每个像素的**样本下限**。
    pub min_samples: u32,
    /// **探测遍数**(用来估方差的那几遍;每个像素都参与)。
    pub probe_passes: u32,
}

impl Default for AdaptiveParams {
    fn default() -> Self {
        AdaptiveParams {
            max_samples: 64,
            min_samples: 4,
            probe_passes: 8,
        }
    }
}

/// 分配的结果(+ 给出处用的统计)。
#[derive(Clone, Debug)]
pub struct Budget {
    /// 逐像素的样本预算。
    pub per_pixel: Vec<u32>,
    /// **实际用的样本总数**(= Σ 预算)。
    pub total: u64,
    /// **同样上限下均匀采样**的样本总数(= 上限 × 像素数)⇒ 两者直接可比。
    pub uniform_total: u64,
    /// 方差尺度(95 分位)。
    pub scale: f64,
    /// 最大方差(实测)。
    pub max_variance: f64,
    /// 平均方差(实测)。
    pub mean_variance: f64,
    /// 拿到方差估计的像素数(样本数 ≥ 2 的那些)。
    pub measured_pixels: u64,
}

/// ★ **按方差分配样本预算**。
///
/// · `variance` —— 逐像素方差(亮度的总体方差;样本数 < 2 的像素取 0)。
/// · `counts` —— 逐像素**已用的样本数**(探测遍数之后的状态)。
pub fn allocate(variance: &[f64], counts: &[u32], params: &AdaptiveParams) -> Budget {
    let count = variance.len().min(counts.len());
    let max_samples = params.max_samples.max(1);
    let min_samples = params.min_samples.clamp(1, max_samples);
    let probe_passes = params.probe_passes.clamp(1, max_samples);
    let mut per_pixel = vec![min_samples; count];
    // —— 尺度:95 分位(排序后取值 ⇒ 与输入顺序无关、与线程数无关)——
    let mut measured: Vec<f64> = Vec::new();
    let mut max_variance = 0.0_f64;
    let mut sum_variance = 0.0_f64;
    for index in 0..count {
        let value = if counts[index] >= 2 && variance[index].is_finite() {
            variance[index].max(0.0)
        } else {
            0.0
        };
        if value > max_variance {
            max_variance = value;
        }
        sum_variance += value;
        if counts[index] >= 2 {
            measured.push(value);
        }
    }
    measured.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let scale = if measured.is_empty() {
        0.0
    } else {
        let position = (((measured.len() as f64 - 1.0) * 0.95).round() as usize)
            .min(measured.len() - 1);
        measured[position]
    };
    let denominator = scale.max(1.0e-12);
    let span = (max_samples - min_samples) as f64;
    for index in 0..count {
        let mut budget = min_samples;
        if counts[index] >= 2 {
            let ratio = (variance[index].max(0.0) / denominator).min(1.0);
            budget = min_samples + (span * ratio).round() as u32;
        }
        // 已经花掉的探测样本不能收回;上限也不能破。
        budget = budget.clamp(min_samples, max_samples).max(probe_passes);
        per_pixel[index] = budget;
    }
    let total: u64 = per_pixel.iter().map(|value| *value as u64).sum();
    Budget {
        per_pixel,
        total,
        uniform_total: max_samples as u64 * count as u64,
        scale,
        max_variance,
        mean_variance: if count == 0 {
            0.0
        } else {
            sum_variance / count as f64
        },
        measured_pixels: measured.len() as u64,
    }
}

/// ★ **逐像素方差**(亮度的一阶/二阶矩 ⇒ 总体方差)。
///
/// · `sum` —— 逐像素亮度**和**;`sum_sq` —— 逐像素亮度**平方和**;`counts` —— 样本数。
/// · 公式:`σ² = E[x²] − E[x]²`(总体方差;`n = 1` ⇒ 0)。
///
/// ★ 求和顺序由调用方保证(**按遍号定序**)⇒ 同样的样本序列 ⇒ 同样的方差。
pub fn variance_from_moments(sum: &[f64], sum_sq: &[f64], counts: &[u32]) -> Vec<f64> {
    let count = sum.len().min(sum_sq.len()).min(counts.len());
    let mut out = vec![0.0_f64; count];
    for index in 0..count {
        let n = counts[index];
        if n < 2 {
            continue;
        }
        let n = n as f64;
        let mean = sum[index] / n;
        let mean_square = sum_sq[index] / n;
        let variance = mean_square - mean * mean;
        out[index] = if variance > 0.0 { variance } else { 0.0 };
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn flat_pixels_get_the_probe_floor() {
        // ★ 平坦的像素拿到**探测遍数**那个下限(已经花掉的探测样本不能收回)。
        let variance = vec![0.0; 16];
        let counts = vec![8u32; 16];
        let params = AdaptiveParams {
            max_samples: 32,
            min_samples: 4,
            probe_passes: 8,
        };
        let budget = allocate(&variance, &counts, &params);
        assert!(budget.per_pixel.iter().all(|value| *value == 8));
        assert_eq!(budget.total, 128);
        assert_eq!(budget.uniform_total, 512);
    }

    #[test]
    fn noisy_pixels_get_more_samples() {
        let mut variance = vec![0.0; 10];
        let counts = vec![8u32; 10];
        variance[0] = 1.0; // 最吵的像素
        let params = AdaptiveParams {
            max_samples: 32,
            min_samples: 4,
            probe_passes: 8,
        };
        let budget = allocate(&variance, &counts, &params);
        assert_eq!(budget.per_pixel[0], 32, "最吵的像素没拿到上限");
        assert!(budget.per_pixel[1] < budget.per_pixel[0]);
        assert!(budget.total < budget.uniform_total, "自适应没省样本");
    }

    #[test]
    fn allocation_is_deterministic() {
        let variance: Vec<f64> = (0..100).map(|index| (index % 17) as f64 * 0.01).collect();
        let counts = vec![8u32; 100];
        let params = AdaptiveParams::default();
        let first = allocate(&variance, &counts, &params);
        let second = allocate(&variance, &counts, &params);
        assert_eq!(first.per_pixel, second.per_pixel);
    }

    #[test]
    fn budget_never_drops_below_probe_passes() {
        let variance = vec![0.0; 8];
        let counts = vec![8u32; 8];
        let params = AdaptiveParams {
            max_samples: 16,
            min_samples: 2,
            probe_passes: 8,
        };
        let budget = allocate(&variance, &counts, &params);
        assert!(budget.per_pixel.iter().all(|value| *value >= 8));
    }

    #[test]
    fn variance_from_moments_matches_the_definition() {
        // 样本 [1, 2, 3] ⇒ 均值 2 ⇒ 总体方差 = (1+0+1)/3 = 2/3。
        let sum = vec![6.0];
        let sum_sq = vec![14.0];
        let counts = vec![3u32];
        let variance = variance_from_moments(&sum, &sum_sq, &counts);
        assert!((variance[0] - 2.0 / 3.0).abs() < 1.0e-12);
    }

    #[test]
    fn single_sample_has_no_variance() {
        let variance = variance_from_moments(&[1.0], &[1.0], &[1]);
        assert_eq!(variance[0], 0.0);
    }
}
