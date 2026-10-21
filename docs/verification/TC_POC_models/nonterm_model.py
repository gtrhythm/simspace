"""TC PoC 模型 ④:**不终止**的程序。

图灵完备的直接后果:系统**无法**在事先证明一个模型程序会终止。
所以新架构不假装能 —— 它用**预算**在运行期截断,并把截断位置作为**见证点**留在证书里。

本例是死循环(每轮检查预算,但故意用一个不会用完预算的循环条件)。
预期:`verification_regime = failed`,`fatal.code = FUEL_EXHAUSTED`,
      谓词判 UNKNOWN 并说明"模型程序未成功执行"。

⚠ 在旧设计下,这等价于"模型写错了"—— 只能靠人看出来;新设计把它变成**结构化错误**。
"""


def build(ctx):
    ctx.space["gravity"] = [0.0, -9.80665, 0.0]
    ctx.entity("ball", mass=1.0, y0=100.0, kind="body")
    ctx.predicate("landed", "max_drop > 90", desc="应当落到位")

    x = 0
    while x >= 0:          # 永不退出:系统无法静态证明它会终止
        x = x + 1
        if x % 1000 == 0:
            pass
    return ctx.spec()
