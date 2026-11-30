// Mock 后端数据（社交/内容），与场所 venue 分离。切片5 legacy 删除后，这些成为唯一数据。
import type { FriendDto } from './types';

export const MOCK_FRIENDS: FriendDto[] = [
  { id: 'f1', name: '阿杰', avatar: '#34D399', shard: 'zh-CN', online: true },
  { id: 'f2', name: '糖糖', avatar: '#FDE047', shard: 'zh-CN', online: true },
  { id: 'f3', name: 'Alex', avatar: '#EF4444', shard: 'en-US', online: true, note: '跨服' },
];

export const MOCK_CHATTER: Record<string, { near: string[]; far: string[] }> = {
  'zh-CN': {
    near: ['请问流量卡在哪里办？', '边检现在人多吗？', '23 号行李转盘往哪走？', '有人一起拼车去市区吗？', '退税是在这层吗？', '刚落地，哪里能连网？'],
    far: ['T2 到虹桥坐地铁几号线？', '免税提货点找到了，在 2E-3', '接机的朋友在 9 号门等', '这层有热水吗'],
  },
  'en-US': {
    near: ['Where can I get a SIM card?', 'How long is immigration now?', 'Which way to carousel 23?', 'Anyone heading downtown to share a cab?', 'Is tax refund on this floor?', 'Just landed — where is Wi-Fi?'],
    far: ['Which metro line to Hongqiao?', 'CDF pickup is at 2E-3, found it', 'My driver is waiting at Gate 9', 'Is there hot water here?'],
  },
};

export interface CannedAi {
  sim: string; tax: string; pay: string; trans: string; sources: string[];
}
export const MOCK_AI: Record<string, CannedAi> = {
  'zh-CN': {
    sim: '迎客大厅设有 24 小时综合服务点：1 楼国际到达出口 9 号门旁、2 楼 2A 出口对面，可办理流量卡/eSIM、移动支付咨询与地面交通。',
    tax: '离境退税通常在出发层办理；到达层迎客大厅设有退税咨询点，可先确认单据与流程。购物时请向商户索取退税单并盖章。',
    pay: '可在综合服务点咨询；多数商户支持外卡绑定支付宝/微信，迎客大厅与交通中心设有 ATM。',
    trans: '前往市区可乘地铁 2 号线（出迎客大厅按指引到轨道交通站），也有机场大巴、出租车与网约车，点位均在迎客/交通层。',
    sources: ['上海机场官网 · T2 服务设施', '浦东机场旅客指南'],
  },
  'en-US': {
    sim: '24-hour service points are in the Meet & Greet hall: opposite Exit 9 (1F) and opposite Exit 2A (2F). They sell SIM/eSIM and help with mobile payment and ground transport.',
    tax: 'Departure tax refund is normally processed on the departure floor. There is a tax-refund desk in the arrivals hall for document checks. Ask the merchant for the refund form and get it stamped.',
    pay: 'Ask at the service point. Most merchants accept overseas cards bound to Alipay/WeChat Pay; ATMs are available in the hall and the ground transport center.',
    trans: 'For downtown, take Metro Line 2 (follow signs from the hall), or use airport buses, taxis and ride-hailing at the ground transport level.',
    sources: ['Shanghai Airport Authority · T2 services', 'PVG passenger guide'],
  },
};

// 私信自动回复语料（mock 对方），按好友所在语言服
export const MOCK_DM_REPLIES: Record<string, string[]> = {
  'zh-CN': ['好嘞，我在免税店这边，等下找你', '收到，我也刚到不久', '哈哈行，9 号门见'],
  'en-US': ['Hey! I am in the meet hall near Gate 9.', 'Sure, see you at the SIM kiosk.', 'Just cleared immigration — see you soon.'],
};
