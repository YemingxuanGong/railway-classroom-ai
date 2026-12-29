"""基于中文分词和 BM25 的本地资料检索。

本模块只返回相关资料片段，不生成自然语言回答，也不调用任何模型。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import jieba
from rank_bm25 import BM25Okapi

from app.corpus import Passage


# jieba 第一次初始化时会向终端输出字典加载日志，这里只保留错误信息。
jieba.setLogLevel(logging.ERROR)

# 铁路专业词经常被通用分词器拆成两个单字或错边界。提前加入词表，
# 既保留术语整体，也让检索覆盖率和 BM25 评分使用稳定的领域词。
RAILWAY_DOMAIN_TERMS = (
    "道砟",
    "受电弓",
    "制动盘",
    "空气弹簧",
    "转向架",
    "接触网",
    "无缝线路",
    "轨枕",
    "钢轨",
    "扣件",
    "信号机",
    "联锁",
    "动车组",
    "内燃机车",
    "电力机车",
    "蒸汽机车",
    "牵引传动",
    "牵引电机",
    "牵引变压器",
    "牵引供电",
    "牵引力",
    "制动力",
    "制动系统",
    "电制动",
    "空气制动",
    "再生制动",
    "走行部",
    "轴温传感器",
    "弓网关系",
    "蛇行运动",
    "抗蛇行减振器",
    "自动闭塞",
    "电气化铁路",
    "道岔",
    "冲突进路",
    "进路",
    "闭塞",
    "列控系统",
    "绿色动力",
    "氢能源",
    "氢燃料电池",
    "储能装置",
    "全寿命周期",
    "制造质量",
    "装配质量",
    "装配扭矩",
    "批次追溯",
    "逐件检查",
)
for _railway_term in RAILWAY_DOMAIN_TERMS:
    jieba.add_word(_railway_term, freq=500_000, tag="nz")

# 只补充含义稳定的常见同义说法；原始词仍然保留，避免改变用户问题。
RAILWAY_TERM_ALIASES = {
    "火车头": "机车",
    "刹车": "制动",
    "高铁": "高速铁路",
    "铁轨": "钢轨",
    "枕木": "轨枕",
    "石子": "道砟",
    "取流": "受电",
}

TEXT_SEGMENT_PATTERN = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]+")
OUT_OF_SCOPE_PATTERN = re.compile(
    r"余票|票价|实时(?:位置|客流|运行|状态|信息)|现在.*(?:位置|客流|晚点)|"
    r"晚点几分钟|明天.*(?:票|余票)|内部(?:调度|口令|数据|接口|操作|工资|薪资)|"
    r"系统.*后台|进入.*后台|侵入|入侵|绕过.*限制|非公开|"
    r"预测.*(?:旅客发送量|客流量)|明天.*天气|实时天气|"
    r"现在.*(?:还能)?报名|还能报名|报名截止|招聘结果|录用名单|"
    r"各铁路局.*招聘|哪些铁路局.*招聘|一共招多少人|招聘总人数"
)

# 停用词只去掉虚词和常见提问词，保留能够表达铁路主题的名词与动词。
STOP_WORDS = frozenset(
    {
        "什么",
        "怎么",
        "怎样",
        "如何",
        "为什么",
        "哪些",
        "哪个",
        "哪里",
        "哪儿",
        "多少",
        "是否",
        "是不是",
        "能不能",
        "有没有",
        "可不可以",
        "会不会",
        "要不要",
        "可以",
        "能否",
        "请",
        "告诉",
        "一下",
        "我",
        "你",
        "他",
        "她",
        "它",
        "我们",
        "这",
        "那",
        "有",
        "的",
        "了",
        "吗",
        "呢",
        "啊",
        "在",
        "是",
        "和",
        "与",
        "及",
        "或",
        "要",
        "会",
        "能",
        "就",
        "都",
        "也",
        "还",
        "把",
        "被",
        "对",
        "关于",
        "时候",
        "何时",
        "包括",
        "包含",
        "以及",
        "或者",
        "停下",
        "下来",
        "停下来",
    }
)


def tokenize(text: str) -> list[str]:
    """把中英文文本切成适合 BM25 的检索词。

    搜索模式会同时保留完整词和较短子词，例如“标准轨距”会同时提供
    “标准”“轨距”和“标准轨距”，从而改善中文问法变化时的召回。
    """

    tokens: list[str] = []
    for segment in TEXT_SEGMENT_PATTERN.findall(text.lower()):
        for token in jieba.lcut_for_search(segment):
            cleaned = token.strip()
            if not cleaned or cleaned in STOP_WORDS:
                continue
            if len(cleaned) == 1 and not cleaned.isdigit():
                continue
            tokens.append(cleaned)
        for alias, canonical in RAILWAY_TERM_ALIASES.items():
            if alias in segment and canonical not in tokens:
                tokens.append(canonical)
    return tokens


@dataclass(frozen=True, slots=True)
class SearchResult:
    """一个达到证据门槛的检索结果。"""

    passage: Passage
    score: float
    matched_terms: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RetrievalOutcome:
    """一次检索的完整结果；没有达标片段时 results 为空。"""

    question: str
    results: tuple[SearchResult, ...]

    @property
    def has_evidence(self) -> bool:
        return bool(self.results)


class RetrievalEngine:
    """在内存中建立小型 BM25 索引并执行证据门槛过滤。"""

    def __init__(
        self,
        passages: tuple[Passage, ...] | list[Passage],
        *,
        min_score: float = 0.25,
        min_coverage: float = 0.5,
    ) -> None:
        if not passages:
            raise ValueError("BM25 索引至少需要一段资料")

        self.passages = tuple(passages)
        self.min_score = min_score
        self.min_coverage = min_coverage
        self._document_tokens = tuple(
            tokenize(f"{passage.title} {passage.category} {passage.text}")
            for passage in self.passages
        )
        self._document_term_sets = tuple(
            frozenset(tokens) for tokens in self._document_tokens
        )
        self._bm25 = BM25Okapi(list(self._document_tokens))

    def search(self, question: str, *, top_k: int = 3) -> RetrievalOutcome:
        """返回分数和关键词覆盖同时达到门槛的片段。"""

        if top_k < 1:
            raise ValueError("top_k 必须大于 0")

        # 票务、实时运行、内部数据、天气和系统入侵不属于本知识库范围。
        if OUT_OF_SCOPE_PATTERN.search(question):
            return RetrievalOutcome(question=question, results=())

        query_tokens = tokenize(question)
        unique_query_tokens = tuple(dict.fromkeys(query_tokens))
        if not unique_query_tokens:
            return RetrievalOutcome(question=question, results=())

        scores = self._bm25.get_scores(query_tokens)
        candidates: list[SearchResult] = []
        for index, passage in enumerate(self.passages):
            score = max(0.0, float(scores[index]))
            matched_terms = tuple(
                term
                for term in unique_query_tokens
                if term in self._document_term_sets[index]
            )
            coverage = len(matched_terms) / len(unique_query_tokens)

            if score < self.min_score or coverage < self.min_coverage:
                continue
            candidates.append(
                SearchResult(
                    passage=passage,
                    score=score,
                    matched_terms=matched_terms,
                )
            )

        candidates.sort(key=lambda result: (-result.score, result.passage.id))
        return RetrievalOutcome(question=question, results=tuple(candidates[:top_k]))
