/* SimSpace 扩展 ABI —— 稳定的二进制接口(C ABI)。
 *
 * 依据:ADR-0035 §4(扩展 ABI)· ADR-0037 §3(一个 ABI、两个调用时机)·
 *       ADR-0040 §2(扩展边界 = 稳定 C ABI;调用粒度 = 作用域)。
 *
 * 设计要点:
 *  1. **一次调用处理整个作用域目标集**(批处理是 ABI 的一部分,不是后来的优化);
 *  2. **能力式供给**:内核只把**声明过**的读槽交给扩展 —— 未声明的量**地址上就够不到**;
 *  3. **写侧对账**:扩展回报**写掩码**,内核按掩码核对(声明写 X 必须真写 X);
 *  4. **不出现**:锁 / 等待 / 获取 / 释放 / 事务 / 聚合结论;
 *  5. **数值域**:扩展写出的每个值都必须是**有限数**(见下面"数值域"一节);
 *  6. **版本**:simspace_abi_version 不兼容 ⇒ 扩展必须重新编译(不猜、不兼容地跑)。
 *
 * 三种调用点共用一个入口函数:
 *   - **函数**(kind = 1):读槽 + 写槽;产出 = 写掩码 + 诊断;
 *   - **判据**(kind = 2):读槽;产出 = result_json({"conclusion":…,"witness":{…}});
 *   - **接触定义**(kind = 3):读槽;产出 = result_json({"contacts":[…]}).
 *
 * 扩展的返回值:0 = 成功;非 0 = simspace_status 里的错误码。
 */

#ifndef SIMSPACE_EXT_H
#define SIMSPACE_EXT_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SIMSPACE_ABI_VERSION 1u

/* ---- 状态码 ---- */
typedef enum {
    SIMSPACE_OK                    = 0,
    SIMSPACE_ERR_UNDECLARED_READ   = 1,  /* 读了没声明的量 */
    SIMSPACE_ERR_CROSS_TARGET_READ  = 2,  /* 读了别的作用对象的量 */
    SIMSPACE_ERR_MODE_MISMATCH     = 3,  /* 归属模式与作用域类别不符 */
    SIMSPACE_ERR_AMBIGUOUS_MEMBER  = 4,  /* 成员对作用域里读成员级量没指定成员 */
    SIMSPACE_ERR_NO_WINDOW_DATA    = 5,  /* 窗口内没有数据 */
    SIMSPACE_ERR_UNDECLARED_WRITE  = 6,  /* 写了没声明的量 */
    SIMSPACE_ERR_CROSS_TARGET_WRITE = 7,  /* 写了别的作用对象的量 */
    SIMSPACE_ERR_CRASH              = 8,  /* 扩展自身崩溃 */
    SIMSPACE_ERR_BAD_RESULT         = 9,  /* 返回值不合法 */
    SIMSPACE_ERR_CRITERION_ERROR   = 10, /* 判据写错了 */
    SIMSPACE_ERR_BAD_CONCLUSION     = 11, /* 结论不合法 */
    SIMSPACE_ERR_MISSING_WITNESS    = 12, /* 结论没有见证点 */
    SIMSPACE_ERR_INCOMPLETE_WITNESS = 13, /* 见证点缺字段 */
    SIMSPACE_ERR_WITNESS_OUTSIDE    = 14, /* 见证点引用读集外的量 */
    SIMSPACE_ERR_NON_FINITE_VALUE  = 15  /* 扩展写出了非有限值(违约) */
} simspace_status;

/* ---- 数值域 ----
 * 扩展写出的每个值都必须是**有限数**(isfinite)。
 * 写入 NaN / ±Inf 视为**违约**:内核把它变成结构化错误
 * (分类 definition · 码 NON_FINITE_VALUE · 位置 = 量@归属键),
 * 那次写**不生效**,该步按 failure_policy 处理。
 * 扩展若自己发现数值坏了,应当**返回非 0 状态**(见 simspace_status),
 * 而不是把非有限值写出来。
 *
 * 反过来:内核在判据聚合时若读到非有限值,不会把它吞掉 ——
 * 结论落**判不了**(不是"不成立"),码 NON_FINITE_HISTORY。
 *
 * 依据:ADR-0041(数值域契约)。
 */

/* ---- 调用点种类 ---- */
typedef enum {
    SIMSPACE_CALL_FUNCTION  = 1,
    SIMSPACE_CALL_CRITERION = 2,
    SIMSPACE_CALL_CONTACT   = 3,
    /* **装载期**调用点(ADR-0037 §3 的两个调用时机之一):
     * 扩展在**装载期**被调用一次,产出成员/属性 —— 之前这个值只存在于
     * Rust 内核内部,公开头文件**漏了它** ⇒ C 侧扩展只能本地补一个
     * `SIMSPACE_CALL_LOAD_LOCAL`,那不是契约。**纯增一个枚举值**:
     * 不改任何既有 ABI 的语义。 */
    SIMSPACE_CALL_LOAD      = 4
} simspace_call_kind;

/* ---- 槽的种类 ---- */
typedef enum {
    SIMSPACE_SLOT_F64   = 1, /* data: double*,    len = 目标数 */
    SIMSPACE_SLOT_F64X3 = 2, /* data: double*,    len = 目标数 * 3 */
    SIMSPACE_SLOT_I64   = 3, /* data: int64_t*,   len = 目标数 */
    SIMSPACE_SLOT_TEXT  = 4  /* data: const char* const*, len = 目标数 */
} simspace_slot_kind;

typedef struct {
    int32_t  kind;
    uint32_t width;   /* 向量宽度(1 = 标量) */
    void    *data;
    uint64_t len;     /* 目标数(向量时是 目标数 * width) */
} simspace_slot;

/* ---- 量引用 ---- */
typedef struct {
    const char *name;
    const char *mode; /* "member" | "pair" */
} simspace_quantity_ref;

/* ---- 调用上下文 ---- */
typedef struct {
    uint32_t abi_version;
    uint32_t kind;                 /* simspace_call_kind */
    double   time;                 /* 当前时刻 */
    double   step;                 /* 当前子步长 */
    double   macro_step;           /* 当前宏步长 */
    uint64_t target_count;         /* 作用域目标数 */
    const char *const *target_ids; /* 每个目标的作用对象标识(A20) */
    const char *const *member_a;   /* 每个目标的第一个成员 */
    const char *const *member_b;   /* 成员对作用域的第二个成员;否则 NULL */
    const simspace_quantity_ref *reads;
    uint64_t read_count;
    const simspace_quantity_ref *writes;
    uint64_t write_count;
    simspace_slot *const *read_slots;   /* 每个读槽的数据(只读) */
    simspace_slot *const *write_slots;  /* 每个写槽的数据(可写) */
    const char *params_json;             /* 参数(判据用);NULL = 无 */
    void *resolver;                      /* 内核内部句柄(扩展不要碰) */
} simspace_call_ctx;

/* ---- 产出 ---- */
typedef struct {
    int32_t  status;       /* simspace_status */
    uint64_t write_mask;   /* 写掩码:第 i 位 = 第 i 个写槽被写了 */
    const char *result_json; /* 判据/接触的产出(JSON 文本);可为 NULL */
    const char *message;     /* 错误说明(可选) */
    /* 结构化错误(可选):{"code":…,"location":…,"reason":…,"suggestion":…,"detail":{…}} */
    const char *error_json;
} simspace_outcome;

/* ---- 扩展入口 ---- */
typedef int32_t (*simspace_ext_fn)(const simspace_call_ctx *ctx, simspace_outcome *outcome);

/* ---- 供扩展调用的能力通道 ---- */

/* 要一片读数据(按**名字**要 ⇒ 内核检查声明与归属)。
 *   member      —— 成员级量时要哪一个成员(NULL = 作用域本身);
 *   other_target—— 要**别的作用对象**的量(用来试越权;不在作用域里 ⇒ CROSS_TARGET_READ)。
 * 成功:返回 SIMSPACE_OK,并把数据填进 out;
 * 失败:返回 simspace_status 里的错误码(不填 out)。 */
int32_t simspace_ctx_request_read(const simspace_call_ctx *ctx,
                                  const char *name,
                                  const char *mode,
                                  const char *member,
                                  const char *other_target,
                                  simspace_slot *out);

/* 要写一个**没在写集里声明**的量(内核按声明核对)。
 * 成功:返回 SIMSPACE_OK;失败:返回错误码。 */
int32_t simspace_ctx_request_write(const simspace_call_ctx *ctx,
                                   const char *name,
                                   const char *mode,
                                   uint64_t target_index,
                                   double value);

/* 读一个已声明读槽的值(按槽下标);失败返回错误码。 */
int32_t simspace_ctx_read_value(const simspace_call_ctx *ctx,
                                 uint64_t read_index,
                                 uint64_t target_index,
                                 double *out);

/* 读一个已声明读槽的文本(按槽下标)。 */
int32_t simspace_ctx_read_text(const simspace_call_ctx *ctx,
                                uint64_t read_index,
                                uint64_t target_index,
                                const char **out);

/* 写一个已声明写槽的值(按槽下标);写掩码由内核维护。 */
int32_t simspace_ctx_write_value(const simspace_call_ctx *ctx,
                                  uint64_t write_index,
                                  uint64_t target_index,
                                  double value);

/* 参数的 JSON 文本(判据用)。 */
const char *simspace_ctx_params(const simspace_call_ctx *ctx);

/* ---- 注册表(内核与扩展库之间的登记面) ---- */
typedef struct {
    const char *id;
    const char *version;
    int32_t kind;          /* simspace_call_kind */
    simspace_ext_fn fn;
} simspace_ext_registration;

/* 外部扩展**自己导出**的符号:一个指向注册项数组的指针。
 * 数组以 id == NULL 结尾。
 *
 * 内核的装载面(ADR-0043):`dlopen(<目录>/<名字>.so)` → dlsym("simspace_ext_registrations")
 * → 逐项注册。**内核自带的注册项一个不少,外部扩展追加**。
 *
 * C 侧写法:
 *     static const simspace_ext_registration entries[] = {
 *         { "fea.criterion", "1.0", SIMSPACE_CALL_CRITERION, fea_criterion },
 *         { NULL, NULL, 0, NULL }
 *     };
 *     const simspace_ext_registration *simspace_ext_registrations(void) {
 *         return entries;
 *     } */
const simspace_ext_registration *simspace_ext_registrations(void);

#ifdef __cplusplus
}
#endif

#endif /* SIMSPACE_EXT_H */
