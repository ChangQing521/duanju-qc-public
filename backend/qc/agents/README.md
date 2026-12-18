# 字幕校对Agent服务

基于 Agent v2 Proposal 架构的字幕校对服务，提供确定性合并、质量验证和可追踪的字幕校对能力。

## 架构概览

```
┌─────────────────────────────────────────────────────────────────┐
│                    OrchestratorAgent（协调器）                    │
├─────────────────────────────────────────────────────────────────┤
│  Phase 1: BasicAgent（只读规则分析）                             │
│  Phase 2: SemanticAgent + SplitterAgent（只读并行 Proposal）     │
│  Phase 3: ConflictResolver（唯一合并入口）                       │
│  Phase 4: ValidatorAgent（返回验证决策）                         │
│  Phase 5: FormatterAgent + 可控重试                              │
└─────────────────────────────────────────────────────────────────┘
```

## Agent说明

所有 Agent 都读取不可变 `JobContext`，只返回 `AgentExecution` 和不可变 `Proposal`。Agent 不得直接修改其他 Agent 的结果；冲突统一交给 `ConflictResolver`。

### 1. BasicAgent（基础校对）
- **职责**：字数检测、格式检查、明显错误识别
- **特点**：无需AI，纯规则驱动，速度快
- **检测内容**：
  - 字数超限
  - 多余空格
  - HTML标签残留
  - 全角/半角混用
  - 重复字
  - 热词匹配

### 2. SemanticAgent（语义校对）
- **职责**：对照剧本检查错字、专名错误、语义不通
- **特点**：需要AI，上下文感知，准确率高
- **创新点**：上下文窗口机制，发送目标字幕+前后N条字幕给AI

### 3. SplitterAgent（断句优化）
- **职责**：智能断句，保护词语完整性
- **特点**：需要AI，支持重试机制
- **核心规则**：
  - 每段≤9个有效字
  - 不拆散词语（人名、地名、普通词语）
  - 不以虚词开头
  - 在主语后、连词处、语气词后断开

### 4. ValidatorAgent（质量验证）
- **职责**：二次审核，纠正AI错误
- **特点**：用AI验证AI，形成交叉验证
- **验证策略**：
  - `none`：不验证
  - `sample`：随机抽样
  - `smart`：智能选择高风险修正
  - `all`：全量验证

### 5. FormatterAgent（格式规范）
- **职责**：输出标准化，数字转换，规则应用
- **特点**：纯规则，无AI，保证输出一致性
- **注意**：不进行强制切分，超长的交给SplitterAgent重试

## 循环重试机制

当FormatterAgent检测到仍超9字的段落时：
1. 不会强制切分（会破坏词语完整性）
2. 返回给SplitterAgent重新断句
3. 带更严格的提示和失败示例
4. 最多重试3次
5. 重试用尽后标记为需要人工复核

## 使用方法

### 1. 独立启动API服务

```bash
# 进入agents目录
cd backend/qc/agents

# 启动服务（端口8001）
python api.py
```

### 2. 调用API

```python
import requests

# 校对请求
response = requests.post(
    "http://localhost:8001/api/v2/proofread",
    json={
        "srt_text": "1\n00:00:01,000 --> 00:00:03,000\n居住在两国边界的平民\n",
        "script_text": "萧县长居住在两国边界的平民区...",
        "max_chars": 9,
        "hotwords": ["萧县长", "平民"],
    },
)

result = response.json()
print(result["corrected_srt"])
```

### 3. 在代码中使用

```python
from qc.agents import OrchestratorAgent, AgentConfig
from qc.settings import DeepSeekSettings

# 配置
config = AgentConfig(
    max_chars=9,
    max_split_retries=3,
    validation_strategy="smart",
)

settings = DeepSeekSettings(
    api_key="your-api-key",
    base_url="https://api.deepseek.com",
    model="deepseek-chat",
)

# 创建协调器
orchestrator = OrchestratorAgent(
    config=config,
    settings=settings,
)

# 执行校对
result = orchestrator.process(
    srt_text="...",
    script_text="...",
    max_chars=9,
)

print(result["corrected_srt"])
```

## 配置说明

配置文件：`config.json`

```json
{
  "max_chars": 9,                    // 每行最大有效字数
  "max_split_retries": 3,           // 断句最大重试次数
  "retry_delay_ms": 100,            // 重试间隔（毫秒）
  "context_window": 2,              // 上下文窗口大小
  "batch_size": 20,                 // 每批处理字幕数
  "max_ai_workers": 20,             // 最大AI并发数
  "validation_strategy": "smart",   // 验证策略
  "sample_rate": 0.2,               // 抽样验证比例
  "ai_timeout": 120.0,              // AI调用超时（秒）
  "max_retries": 3,                 // AI调用最大重试次数
  "enable_basic_agent": true,       // 启用基础Agent
  "enable_semantic_agent": true,    // 启用语义Agent
  "enable_splitter_agent": true,    // 启用断句Agent
  "enable_validator_agent": true,   // 启用验证Agent
  "enable_formatter_agent": true    // 启用格式Agent
}
```

## 运行测试

```bash
# 运行所有测试
pytest backend/qc/agents/tests/

# 运行特定测试
pytest backend/qc/agents/tests/test_basic_agent.py
pytest backend/qc/agents/tests/test_splitter_agent.py
pytest backend/qc/agents/tests/test_orchestrator.py
```

## API接口

### POST /api/v2/proofread
执行字幕校对

**请求参数**：
- `srt_text`：SRT字幕文本（必填）
- `script_text`：剧本文本（可选）
- `max_chars`：每行最大有效字数（默认9）
- `rewrite_rules`：替换规则（可选）
- `hotwords`：热词列表（可选）

**响应**：
```json
{
  "schema_version": "2.0",
  "status": "success",
  "corrected_srt": "修正后的SRT文本",
  "subtitles": [...],
  "corrections": [...],
  "diagnostics": {
    "agent_reports": {...},
    "warnings": [...],
    "needs_review": [...],
    "retry_history": [...],
    "metrics": {...}
  },
  "error": null
}
```

### GET /api/v2/config
获取当前配置

### PUT /api/v2/config
更新配置

### GET /api/v2/agents
列出所有Agent

## 集成

主应用通过 `AgentSubtitleService` 直接消费 v2 结果，并将结果放入任务的 `subtitle_qc` 字段。前端读取 `status`、`subtitles` 和 `diagnostics`，不再依赖旧的 legacy 转换字段。
