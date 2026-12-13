//! `parallel` —— **帧内并行的小工具**(零第三方依赖 · 只用标准库)。
//!
//! ## 口径(与渲染侧纪律对齐)
//!
//! · **只在 `--mode statistical` 启用**;`deterministic` / `free` 一律单线程
//!   ⇒ 证据轨(`--preset quality`)**逐字节不变**(缺省即不变)。
//! · ★ **分片不改变结果**:本模块提供的并行**只把"互不相干的像素/格子"分给不同线程**,
//!   **没有任何跨像素归约** ⇒ 每个像素/格子的计算只依赖它自己
//!   ⇒ **线程数不影响输出** ⇒ 同线程数必然逐字节相同,不同线程数也逐字节相同。
//!   (所以"顺序与 tile 划分绑定"这条纪律在本实现里是**平凡满足**的:划分不参与归约。)
//! · **不开随机数**:并行只搬运工作,不改采样序列(Halton / Poisson 盘仍是固定序列)。
//!
//! ## 为什么用"行带"而不是"二维 tile"
//!
//! 光栅化是**逐像素写 z 缓冲**("先写者胜"):同一个像素只能由**一个**线程写
//! ⇒ 划分必须**按行**切(每行只属于一个线程)⇒ 每个线程只写自己的行区间。
//! 帧缓冲按行主序存放 ⇒ 行带 = 连续的行 ⇒ 拷贝/借用都便宜。

/// ★ **线程数**:`0` = 自动(取本机可用并行度);`1` = 单线程;`n` = 最多 n 个。
///
/// ★ **上限 = 本机可用并行度**:不许凭空开比机器更多的线程(超订 ⇒ 反而更慢)。
pub fn resolve_threads(requested: usize) -> usize {
    if requested == 1 {
        return 1;
    }
    let available = std::thread::available_parallelism()
        .map(|value| value.get())
        .unwrap_or(1)
        .max(1);
    if requested == 0 {
        return available;
    }
    requested.min(available)
}

/// ★ **行带边界**(累积行号):返回 `带数 + 1` 个数,`bounds[i]…bounds[i+1]` = 第 i 带。
///
/// · 带数 = `min(threads, 行数)`(行数不够就不造空带);
/// · 余数**分给靠前的带**(行数不整除时 ⇒ 前几带多一行)⇒ 划分只依赖行数与线程数
///   ⇒ **可复现**(同样的两个数 ⇒ 同样的划分)。
pub fn band_bounds(rows: usize, threads: usize) -> Vec<usize> {
    let threads = threads.max(1);
    if threads <= 1 || rows == 0 {
        return vec![0, rows];
    }
    let bands = threads.min(rows);
    let base = rows / bands;
    let extra = rows % bands;
    let mut bounds = Vec::with_capacity(bands + 1);
    bounds.push(0);
    let mut acc = 0usize;
    for index in 0..bands {
        acc += base + usize::from(index < extra);
        bounds.push(acc);
    }
    bounds
}

/// ★ 把一段数据按**行边界**切成互不相邻的可变借用(安全 Rust:反复 `split_at_mut`)。
///
/// `row_bounds` 是**行号**的累积边界,`row_len` 是**每行元素数**。
/// 返回的切片与行带**一一对应**(顺序不变)⇒ 第 i 段就是第 i 带的行。
pub fn split_by_bounds<'a, T>(
    data: &'a mut [T],
    row_bounds: &[usize],
    row_len: usize,
) -> Vec<&'a mut [T]> {
    let element_bounds: Vec<usize> = row_bounds
        .iter()
        .map(|rows| rows.saturating_mul(row_len))
        .collect();
    let mut out = Vec::with_capacity(element_bounds.len().saturating_sub(1));
    split_rec(data, &element_bounds, &mut out);
    out
}

/// 递归切分:`bounds` 是**相对本段**的累积边界(`bounds[0] == 0`、末元素 = 本段长度)。
fn split_rec<'a, T>(data: &'a mut [T], bounds: &[usize], out: &mut Vec<&'a mut [T]>) {
    let pieces = bounds.len().saturating_sub(1);
    if pieces <= 1 {
        out.push(data);
        return;
    }
    let mid = pieces / 2;
    let cut = bounds[mid];
    let (left, right) = data.split_at_mut(cut);
    // 左段:边界取 `bounds[..=mid]`(末元素 = 左段长度)。
    split_rec(left, &bounds[..=mid], out);
    // 右段:边界整体平移 `cut`(首元素回到 0)。
    let shifted: Vec<usize> = bounds[mid..].iter().map(|value| value - cut).collect();
    split_rec(right, &shifted, out);
}

/// ★ 把一个切片切成**每个元素一段**的互不相邻的可变借用(安全 Rust:反复 `split_at_mut`)。
///
/// 用来把"每线程一件"(比如每个线程一个缓冲带)分开借出去。
pub fn split_each_mut<T>(items: &mut [T]) -> Vec<&mut T> {
    let mut out = Vec::with_capacity(items.len());
    split_each_rec(items, &mut out);
    out
}

fn split_each_rec<'a, T>(items: &'a mut [T], out: &mut Vec<&'a mut T>) {
    if items.is_empty() {
        return;
    }
    if items.len() == 1 {
        out.push(&mut items[0]);
        return;
    }
    let mid = items.len() / 2;
    let (left, right) = items.split_at_mut(mid);
    split_each_rec(left, out);
    split_each_rec(right, out);
}

/// ★ **把一批"件"分给线程**:每件被**移动**进一个线程 ⇒ 线程之间**不共享可变状态**。
///
/// · `items.len() <= 1` ⇒ **不 spawn 线程**(单线程路径逐字节不变、也不多付线程开销);
/// · 否则用 `std::thread::scope`(**结构化并发**:作用域结束 ⇒ 全部线程已 join ⇒ 不留游离线程);
/// · ★ **结果按输入顺序返回**(不是完成顺序)⇒ 调用方拿到的序列是确定的。
pub fn run_on_items<T: Send, R: Send>(
    items: Vec<T>,
    work: impl Fn(T) -> R + Send + Sync,
) -> Vec<R> {
    if items.len() <= 1 {
        return items.into_iter().map(&work).collect();
    }
    std::thread::scope(|scope| {
        let work = &work;
        let handles: Vec<_> = items
            .into_iter()
            .map(|item| scope.spawn(move || work(item)))
            .collect();
        handles
            .into_iter()
            .map(|handle| handle.join().expect("渲染线程 panic ⇒ 整个渲染失败"))
            .collect()
    })
}

/// ★ **G6.5:定序并行**的结果袋。
///
/// · `by_index` = **按下标归位**的结果(不是完成顺序)⇒ 顺序只依赖下标 ⇒ **与线程数无关**;
/// · `completion` = **完成顺序**(哪一份先算完)—— 只给"故障注入"用:
///   证明"按完成顺序求和"确实会改变结果(负向测试的牙齿)。
pub struct Ordered<R> {
    /// 按下标归位的结果。
    pub by_index: Vec<R>,
    /// 完成顺序(下标序列)。
    pub completion: Vec<usize>,
}

/// ★ **G6.5:定序并行** —— 把 `count` 份**彼此独立**的活分给最多 `max_threads` 个线程。
///
/// · **动态取活**(原子计数器)⇒ 各份活的耗时不均也能收敛(静态分块会卡在"某一遍特别慢"上);
/// · ★ **结果按下标归位** ⇒ 调用方拿到的顺序**只依赖下标** ⇒ **与线程数无关**
///   —— 累积框架要的正是这条:**求和顺序可以钉死**(f64 加法不满足结合律);
/// · ★ 顺带记下**完成顺序** —— 只给"故障注入"用(见 `Ordered::completion`)。
/// · `max_threads <= 1` ⇒ **不 spawn 线程**(单线程路径与手写循环逐字节一致)。
pub fn run_indexed_ordered<R: Send>(
    count: usize,
    max_threads: usize,
    work: impl Fn(usize) -> R + Sync,
) -> Ordered<R> {
    if count == 0 {
        return Ordered {
            by_index: Vec::new(),
            completion: Vec::new(),
        };
    }
    let threads = max_threads.max(1).min(count);
    if threads == 1 {
        // ★ 单线程:顺序天然就是下标序(⇒ 与并行路径的下标序一致)。
        let mut by_index = Vec::with_capacity(count);
        let mut completion = Vec::with_capacity(count);
        for index in 0..count {
            by_index.push(work(index));
            completion.push(index);
        }
        return Ordered {
            by_index,
            completion,
        };
    }
    let slots: std::sync::Mutex<Vec<Option<R>>> =
        std::sync::Mutex::new((0..count).map(|_| None).collect());
    let done: std::sync::Mutex<Vec<usize>> = std::sync::Mutex::new(Vec::with_capacity(count));
    let next = std::sync::atomic::AtomicUsize::new(0);
    std::thread::scope(|scope| {
        let work = &work;
        let slots = &slots;
        let done = &done;
        let next = &next;
        for _ in 0..threads {
            scope.spawn(move || loop {
                let index = next.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                if index >= count {
                    break;
                }
                let value = work(index);
                {
                    let mut guard = slots.lock().expect("槽位锁 poisoned");
                    guard[index] = Some(value);
                }
                done.lock().expect("完成序锁 poisoned").push(index);
            });
        }
    });
    let mut by_index: Vec<R> = Vec::with_capacity(count);
    {
        let mut guard = slots.into_inner().expect("槽位锁 poisoned");
        for slot in guard.iter_mut() {
            by_index.push(slot.take().expect("每一份活都有结果"));
        }
    }
    let completion = done.into_inner().expect("完成序锁 poisoned");
    Ordered {
        by_index,
        completion,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn band_bounds_cover_all_rows() {
        for rows in [0usize, 1, 5, 7, 16] {
            for threads in [1usize, 2, 3, 8, 64] {
                let bounds = band_bounds(rows, threads);
                assert_eq!(bounds.first().copied(), Some(0));
                assert_eq!(bounds.last().copied(), Some(rows));
                if rows > 0 {
                    assert!(
                        bounds.windows(2).all(|w| w[0] < w[1]),
                        "带必须非空且递增"
                    );
                }
                assert_eq!(bounds.len() - 1, threads.min(rows.max(1)));
            }
        }
    }

    #[test]
    fn band_bounds_are_deterministic() {
        assert_eq!(band_bounds(100, 7), band_bounds(100, 7));
        // 余数分给靠前的带。
        assert_eq!(band_bounds(10, 3), vec![0, 4, 7, 10]);
    }

    #[test]
    fn split_by_bounds_gives_disjoint_row_ranges() {
        let mut data: Vec<u32> = (0..20).collect();
        let bounds = band_bounds(5, 3);
        let mut parts = split_by_bounds(&mut data, &bounds, 4);
        assert_eq!(parts.len(), 3);
        for (index, part) in parts.iter_mut().enumerate() {
            let start = bounds[index] * 4;
            assert_eq!(part.len(), (bounds[index + 1] - bounds[index]) * 4);
            for (offset, value) in part.iter().enumerate() {
                assert_eq!(*value as usize, start + offset);
            }
        }
    }

    #[test]
    fn run_on_items_executes_every_item() {
        let items: Vec<usize> = (0..16).collect();
        let total = std::sync::atomic::AtomicUsize::new(0);
        run_on_items(items, |item| {
            total.fetch_add(item, std::sync::atomic::Ordering::Relaxed);
        });
        assert_eq!(total.load(std::sync::atomic::Ordering::Relaxed), (0..16).sum());
    }

    // ★ **G6.5:定序并行**的核心纪律:**结果按下标归位 ⇒ 与线程数无关**。
    #[test]
    fn run_indexed_ordered_is_index_stable_across_thread_counts() {
        for threads in [1usize, 2, 3, 4, 8, 16, 64] {
            let out = run_indexed_ordered(32, threads, |index| index * 7 + 1);
            let expected: Vec<usize> = (0..32).map(|i| i * 7 + 1).collect();
            assert_eq!(out.by_index, expected, "线程数 {} 下结果顺序变了", threads);
        }
    }

    #[test]
    fn run_indexed_ordered_completion_order_is_a_permutation() {
        let out = run_indexed_ordered(64, 8, |index| index);
        let mut sorted = out.completion.clone();
        sorted.sort_unstable();
        assert_eq!(sorted, (0..64).collect::<Vec<usize>>());
        assert_eq!(out.by_index.len(), 64);
    }

    #[test]
    fn run_indexed_ordered_handles_zero_and_one() {
        let out = run_indexed_ordered(0, 8, |index| index);
        assert!(out.by_index.is_empty());
        assert!(out.completion.is_empty());
        let out = run_indexed_ordered(1, 8, |index| index + 100);
        assert_eq!(out.by_index, vec![100]);
        assert_eq!(out.completion, vec![0]);
    }
}
