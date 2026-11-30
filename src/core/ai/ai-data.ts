// AI 快捷问题（按语言服）与「回答附带的 POI 卡片」映射。文案外置。
export const AI_QUESTIONS: Record<string, [string, string][]> = {
  'zh-CN': [
    ['sim', '流量卡/eSIM 在哪办？'],
    ['tax', '怎么办离境退税？'],
    ['pay', '境外卡怎么支付？'],
    ['trans', '怎么去市区？'],
  ],
  'en-US': [
    ['sim', 'Where to get a SIM/eSIM?'],
    ['tax', 'How does tax refund work?'],
    ['pay', 'Paying with an overseas card?'],
    ['trans', 'How to get downtown?'],
  ],
};

// key → 回答后在地图定位/路线的 POI id（无则不给卡）
export const AI_CARD: Record<string, string> = {
  sim: 'sim-kiosk',
  tax: 'tax-refund',
  pay: 'sim-kiosk',
};
