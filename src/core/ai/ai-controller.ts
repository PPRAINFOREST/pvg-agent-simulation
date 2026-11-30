// AiController：维护 AI 会话快照，问答走 ApiClient.askAi（mock=内置 canned，http=后端知识库/RAGFlow）。
import type { ApiClient } from '../api/client';
import { AI_QUESTIONS, AI_CARD } from './ai-data';

export interface AiEntry {
  q?: boolean;          // true=用户提问（右对齐）
  t: string;            // 文本
  poi?: string | null;  // 附带 POI 卡片 id
  sources?: string[];   // 引用来源
  queueP50?: number;    // 该设施实时排队等待（秒）
  queueP90?: number;
}

export class AiController {
  log: AiEntry[] = [];
  shard = 'zh-CN';
  private sessionId?: string;
  /** 快照变化 → shell 重绘 AI 面板 */
  onChange: () => void = () => {};

  constructor(private api: ApiClient) {}

  setShard(s: string): void { this.shard = s; }

  quick(): [string, string][] {
    return AI_QUESTIONS[this.shard] || AI_QUESTIONS['zh-CN'];
  }

  /** 提问；返回需在地图定位的 POI id（可能为 null）。http 模式以后端 action 的 poiId 为准。 */
  async ask(k: string): Promise<string | null> {
    const q = this.quick().find((x) => x[0] === k);
    if (!q) return null;
    this.log.push({ q: true, t: q[1] });
    this.onChange();
    const res = await this.api.askAi({
      question: q[1], shard: this.shard, floor: 'L2', sessionId: this.sessionId,
    });
    this.sessionId = res.sessionId;
    const poi = res.poiId || AI_CARD[k] || null;
    this.log.push({
      t: res.answer, poi, sources: res.sources,
      queueP50: res.queueP50, queueP90: res.queueP90,
    });
    this.onChange();
    return poi;
  }
}
