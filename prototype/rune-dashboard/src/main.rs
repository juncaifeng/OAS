//! Static prototype of the OAS "today dashboard" page in Rune.
//!
//! `cargo run -- --snap target/dashboard.png` renders it headlessly.

#![forbid(unsafe_code)]

use rune::tok::{self, Family};
use rune::{AppSpec, Color, Cx, El, TextStyle, col, el, oklch, oklcha, row, text};

#[derive(Default)]
struct State;

const ACCENT_L: f32 = 0.68;

fn sans(size: f32, weight: f32) -> TextStyle {
    TextStyle::new(size, weight).family(Family::Named(
        "Microsoft YaHei, Noto Sans CJK SC, PingFang SC",
    ))
}

fn mono(size: f32, weight: f32) -> TextStyle {
    TextStyle::new(size, weight).family(Family::Mono)
}

fn accent() -> Color {
    oklch(ACCENT_L, 0.19, 38.0)
}

fn hairline(dark: bool) -> Color {
    if dark { oklcha(1.0, 0.0, 0.0, 0.08) } else { oklcha(0.0, 0.0, 0.0, 0.1) }
}

fn card(t: &tok::Theme) -> El {
    col()
        .fill(t.card)
        .radius(10.0)
        .border(1.0, t.card_border)
        .padding(14.0)
        .gap(8.0)
}

fn section_title(t: &tok::Theme, title: &str, meta: &str) -> El {
    row()
        .w_full()
        .items_center()
        .justify_between()
        .child(text(title).font(sans(14.0, 600.0)).color(t.text))
        .child(text(meta).font(sans(10.0, 400.0)).color(t.text_secondary))
}

fn pill(t: &tok::Theme, label: &str, active: bool) -> El {
    el()
        .px(9.0)
        .py(5.0)
        .radius(6.0)
        .fill(if active { oklcha(1.0, 0.0, 0.0, 0.09) } else { t.card })
        .border(1.0, t.card_border)
        .child(
            text(label)
                .font(sans(11.0, if active { 600.0 } else { 400.0 }))
                .color(if active { t.text } else { t.text_secondary }),
        )
}

fn header(t: &tok::Theme) -> El {
    row()
        .w_full()
        .items_end()
        .justify_between()
        .child(
            col()
                .gap(3.0)
                .child(
                    text("大盘 / OVERVIEW")
                        .font(mono(9.5, 500.0))
                        .color(t.text_secondary),
                )
                .child(text("今日大盘").font(sans(24.0, 700.0)).color(t.text))
                .child(
                    text("任务执行情况、用时分布与次数统计")
                        .font(sans(11.5, 400.0))
                        .color(t.text_secondary),
                ),
        )
        .child(
            row()
                .items_center()
                .gap(8.0)
                .child(
                    text("更新于 12:40")
                        .font(mono(10.0, 400.0))
                        .color(t.text_secondary),
                )
                .child(pill(t, "今日", true))
                .child(pill(t, "昨日", false))
                .child(pill(t, "近 7 天", false))
                .child(pill(t, "刷新", false))
                .child(
                    el()
                        .px(12.0)
                        .py(6.0)
                        .radius(6.0)
                        .fill(accent())
                        .child(text("导出报表").font(sans(11.0, 700.0)).color(oklch(0.18, 0.02, 38.0))),
                ),
        )
}

fn metric(t: &tok::Theme, label: &str, value: &str, unit: &str, detail: &str) -> El {
    card(t)
        .grow(1.0)
        .min_w(0.0)
        .gap(3.0)
        .child(
            text(label)
                .font(sans(10.5, 500.0))
                .color(t.text_secondary),
        )
        .child(
            row()
                .items_end()
                .gap(4.0)
                .child(text(value).font(sans(23.0, 650.0)).color(t.text))
                .child(
                    text(unit)
                        .font(sans(10.0, 400.0))
                        .color(t.text_secondary),
                ),
        )
        .child(text(detail).font(sans(9.5, 400.0)).color(t.text_secondary))
}

fn metrics(t: &tok::Theme) -> El {
    row()
        .w_full()
        .gap(10.0)
        .child(metric(t, "执行次数", "42", "次", "失败 2 次 · 跳过 3 次"))
        .child(metric(t, "成功率", "95.2", "%", "共 42 次执行"))
        .child(metric(t, "总用时", "6h 12m", "", "平均 8 分 52 秒 / 次"))
        .child(metric(t, "定时 / 轮询", "9 / 33", "", "定时任务占 21%"))
        .child(metric(t, "异常与跳过", "5", "次", "窗口外、探针未满足、失败"))
}

const HOURLY: [u32; 24] = [
    0, 0, 1, 0, 0, 1, 2, 0, 1, 1, 1, 2, 9, 1, 0, 1, 1, 1, 7, 11, 5, 2, 2, 1,
];

fn hourly_chart(t: &tok::Theme, dark: bool) -> El {
    let peak = HOURLY.iter().copied().max().unwrap_or(1).max(1);
    let mut bars = row().w_full().grow(1.0).min_h(0.0).items_end().gap(4.0);
    for (hour, count) in HOURLY.iter().enumerate() {
        let ratio = *count as f32 / peak as f32;
        let fill = if *count > 0 && *count == peak {
            accent()
        } else if *count > 0 {
            oklcha(1.0, 0.0, 0.0, 0.16)
        } else {
            hairline(dark)
        };
        let label = if hour % 3 == 0 { format!("{hour:02}") } else { String::new() };
        bars = bars.child(
            col()
                .grow(1.0)
                .h_full()
                .justify_end()
                .items_center()
                .gap(4.0)
                .child(
                    el()
                        .w_full()
                        .h_frac(if *count == 0 { 0.01 } else { 0.06 + ratio * 0.86 })
                        .min_h(2.0)
                        .radius(3.0)
                        .fill(fill),
                )
                .child(
                    text(label)
                        .font(mono(8.0, 400.0))
                        .color(t.text_secondary),
                ),
        );
    }

    card(t)
        .grow(1.0)
        .gap(10.0)
        .child(section_title(t, "每小时执行次数", "共 42 次 · 峰值 19:00"))
        .child(bars)
}

fn donut(t: &tok::Theme) -> El {
    let legend = [
        ("御魂副本", "2h 28m", "40%", oklch(0.7, 0.14, 30.0)),
        ("结界突破", "1h 02m", "17%", oklch(0.7, 0.12, 250.0)),
        ("业原火", "1h 26m", "20%", oklch(0.72, 0.13, 285.0)),
        ("其他", "1h 00m", "17%", oklch(0.66, 0.02, 265.0)),
    ];

    let mut legend_rows = col().w_full().gap(5.0);
    for (name, time, pct, color) in legend {
        legend_rows = legend_rows.child(
            row()
                .w_full()
                .items_center()
                .gap(6.0)
                .child(el().size(6.0, 6.0).radius(2.0).fill(color))
                .child(text(name).font(sans(10.0, 400.0)).color(t.text).grow(1.0))
                .child(text(time).font(mono(9.5, 400.0)).color(t.text_secondary))
                .child(text(pct).font(mono(9.5, 400.0)).color(t.text_secondary)),
        );
    }

    card(t)
        .w(300.0)
        .gap(8.0)
        .child(section_title(t, "用时分布", "总用时 6h 12m"))
        .child(
            col()
                .w_full()
                .items_center()
                .gap(6.0)
                .child(
                    el()
                        .size(96.0, 96.0)
                        .radius(48.0)
                        .border(14.0, oklch(0.7, 0.14, 30.0))
                        .center()
                        .child(
                            el()
                                .size(68.0, 68.0)
                                .radius(34.0)
                                .fill(t.card),
                        ),
                )
                .child(text("6h 12m").font(mono(15.0, 600.0)).color(t.text))
                .child(text("总用时").font(sans(9.0, 400.0)).color(t.text_secondary)),
        )
        .child(legend_rows)
}

struct Rank {
    name: &'static str,
    count: f32,
    time: &'static str,
    rate: &'static str,
    color: Color,
}

fn ranking(t: &tok::Theme) -> El {
    let rows = [
        Rank { name: "御魂副本", count: 12.0, time: "2h 20m", rate: "100%", color: oklch(0.7, 0.15, 30.0) },
        Rank { name: "结界突破", count: 8.0, time: "0h 42m", rate: "100%", color: oklch(0.7, 0.12, 250.0) },
        Rank { name: "业原火", count: 6.0, time: "1h 02m", rate: "83%", color: oklch(0.72, 0.13, 285.0) },
        Rank { name: "寮 boss", count: 4.0, time: "0h 39m", rate: "100%", color: oklch(0.74, 0.13, 210.0) },
        Rank { name: "逢魔之时", count: 3.0, time: "0h 26m", rate: "100%", color: oklch(0.72, 0.15, 55.0) },
        Rank { name: "阴界之门", count: 3.0, time: "0h 32m", rate: "100%", color: oklch(0.72, 0.12, 155.0) },
    ];
    let max = 12.0;

    let mut list = col().w_full().gap(7.0);
    for item in rows {
        list = list.child(
            row()
                .w_full()
                .items_center()
                .gap(8.0)
                .child(el().size(7.0, 7.0).radius(2.0).fill(item.color))
                .child(text(item.name).font(sans(10.5, 500.0)).color(t.text).w(96.0))
                .child(
                    el()
                        .w(210.0)
                        .h(6.0)
                        .radius(3.0)
                        .fill(oklcha(1.0, 0.0, 0.0, 0.06))
                        .child(
                            el()
                                .w(210.0 * item.count / max)
                                .h(6.0)
                                .radius(3.0)
                                .fill(item.color),
                        ),
                )
                .child(text(format!("{}", item.count as u32)).font(mono(9.5, 500.0)).color(t.text).w(26.0))
                .child(text(item.time).font(mono(9.5, 400.0)).color(t.text_secondary).w(56.0))
                .child(text(item.rate).font(mono(9.5, 500.0)).color(oklch(0.72, 0.13, 155.0))),
        );
    }

    card(t)
        .grow(1.0)
        .min_w(0.0)
        .gap(10.0)
        .child(section_title(t, "任务次数排行", "共 42 次 · 6 个任务"))
        .child(list)
}

fn exceptions(t: &tok::Theme) -> El {
    let rows = [
        ("08:02", "御魂副本 · 第 6 层", "体力不足，已跳过", "跳过"),
        ("08:47", "结界突破 × 10", "奖励次数已满 130/130", "跳过"),
        ("08:13", "逢魔之时", "窗口外触发，已记录", "跳过"),
        ("07:58", "花合战日常", "今日未启用", "跳过"),
        ("07:31", "御魂副本 · 第 6 层", "网络波动，重试 1 次后成功", "失败"),
    ];

    let mut list = col().w_full().gap(6.0);
    for (time, name, reason, kind) in rows {
        let badge_color = if kind == "跳过" { t.text_secondary } else { oklch(0.7, 0.16, 25.0) };
        list = list.child(
            el()
                .w_full()
                .fill(t.bg)
                .radius(7.0)
                .border(1.0, hairline(true))
                .px(9.0)
                .py(6.0)
                .child(
                    row()
                        .w_full()
                        .items_center()
                        .gap(8.0)
                        .child(text(time).font(mono(9.0, 400.0)).color(t.text_secondary).w(40.0))
                        .child(
                            col()
                                .grow(1.0)
                                .min_w(0.0)
                                .gap(1.0)
                                .child(text(name).font(sans(10.0, 500.0)).color(t.text))
                                .child(text(reason).font(sans(9.0, 400.0)).color(t.text_secondary)),
                        )
                        .child(text(kind).font(sans(9.0, 600.0)).color(badge_color)),
                ),
        );
    }

    card(t)
        .w(320.0)
        .gap(9.0)
        .child(section_title(t, "异常与跳过", "共 5 条"))
        .child(list)
}

fn view(_s: &State, _cx: &mut Cx<State>) -> El {
    let t = tok::theme(true);
    col()
        .w_full()
        .h_full()
        .fill(t.bg)
        .padding(20.0)
        .gap(12.0)
        .child(header(&t))
        .child(metrics(&t))
        .child(
            row()
                .w_full()
                .h(260.0)
                .gap(10.0)
                .child(hourly_chart(&t, true))
                .child(donut(&t)),
        )
        .child(
            row()
                .w_full()
                .grow(1.0)
                .min_h(0.0)
                .gap(10.0)
                .child(ranking(&t))
                .child(exceptions(&t)),
        )
}

fn main() {
    rune::run(AppSpec::new(
        "OAS Dashboard Prototype",
        (1280.0, 840.0),
        State::default,
        view,
    ));
}
