// 模拟「在场真人」种子数据（按语言服两套）。属于模拟后端的社交世界数据；接 api 后由 presence.human 提供。
export interface SeedHuman {
  id: string;
  n: string;   // 昵称
  c: string;   // 头像色
  x: number; y: number;
}

export const SEED_HUMANS: Record<string, SeedHuman[]> = {
  'zh-CN': [
    { id: 'h1', n: '小航', c: '#38BDF8', x: -360, y: -80 },
    { id: 'h2', n: '阿杰', c: '#34D399', x: -60, y: -120 },
    { id: 'h3', n: 'Mia', c: '#F472B6', x: -260, y: 150 },
    { id: 'h4', n: '旅行者-周', c: '#A78BFA', x: 120, y: -100 },
    { id: 'h5', n: '老王', c: '#FB923C', x: -160, y: -30 },
    { id: 'h6', n: '糖糖', c: '#FDE047', x: -410, y: 40 },
    { id: 'h7', n: 'Leo', c: '#2DD4BF', x: 60, y: 150 },
    { id: 'h8', n: '北方的鹿', c: '#60A5FA', x: 200, y: -150 },
  ],
  'en-US': [
    { id: 'h1', n: 'Emma', c: '#F59E0B', x: -360, y: -80 },
    { id: 'h2', n: 'Alex', c: '#EF4444', x: -60, y: -120 },
    { id: 'h3', n: 'Yuki', c: '#EC4899', x: -260, y: 150 },
    { id: 'h4', n: 'Ivan', c: '#8B5CF6', x: 120, y: -100 },
    { id: 'h5', n: 'Maria', c: '#10B981', x: -160, y: -30 },
    { id: 'h6', n: 'John', c: '#3B82F6', x: -410, y: 40 },
    { id: 'h7', n: 'Fatima', c: '#F97316', x: 60, y: 150 },
    { id: 'h8', n: 'David', c: '#06B6D4', x: 200, y: -150 },
  ],
};
