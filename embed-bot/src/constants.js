export const LIMITS = Object.freeze({
  EMBED_NAME: 50,
  EMBED_TITLE: 256,
  EMBED_DESCRIPTION: 4000,
  EMBED_FOOTER: 1500,
  EMBED_TOTAL: 6000,
  URL: 2048,
  BUTTON_LABEL: 80,
  BUTTON_EMOJI: 64,
  BACK_LABEL: 80,
  LEVEL_TITLE: 256,
  LEVEL_DESCRIPTION: 3500,
  LEVEL_FOOTER: 1000,
  PLAN_NAME: 80,
  PLAN_PRICE: 80,
  PLAN_RAM: 80,
  PLAN_CPU: 150,
  PLAN_STORAGE: 150,
  PLAN_DDOS: 200,
  PLAN_LOCATION: 150,
  PLAN_FEATURES: 800,
  PLAN_DESCRIPTION: 1500,
  MAX_MAIN_BUTTONS: 25,
  MAX_OPTIONS_PER_BUTTON: 24,
  MAX_PLANS_PER_OPTION: 24,
  BUTTONS_PER_ROW: 5,
  MAX_ROWS: 5,
  COMPONENT_ID: 100,
});

/** Named colors accepted anywhere a hex color is accepted. */
export const COLOR_NAMES = Object.freeze({
  blurple: 0x5865f2,
  brand: 0x5865f2,
  blue: 0x3498db,
  navy: 0x34495e,
  green: 0x2ecc71,
  darkgreen: 0x1e8449,
  red: 0xe74c3c,
  darkred: 0x992d22,
  yellow: 0xf1c40f,
  gold: 0xf5b041,
  orange: 0xe67e22,
  purple: 0x9b59b6,
  darkpurple: 0x71368a,
  pink: 0xeb459e,
  teal: 0x1abc9c,
  aqua: 0x1abc9c,
  gray: 0x95a5a6,
  grey: 0x95a5a6,
  darkgray: 0x2c3e50,
  darkgrey: 0x2c3e50,
  black: 0x000000,
  white: 0xffffff,
});

export const BUTTON_STYLE_VALUES = Object.freeze({
  primary: 1,
  secondary: 2,
  success: 3,
  danger: 4,
});

export const BUTTON_STYLE_NAMES = Object.freeze({
  1: 'Primary',
  2: 'Secondary',
  3: 'Success',
  4: 'Danger',
});

/** Only non-link styles are valid for interactive menu buttons. */
export const BUTTON_STYLE_CHOICES = Object.freeze([
  { name: 'Primary (blurple)', value: 'Primary' },
  { name: 'Secondary (gray)', value: 'Secondary' },
  { name: 'Success (green)', value: 'Success' },
  { name: 'Danger (red)', value: 'Danger' },
]);

export const DEFAULTS = Object.freeze({
  COLOR: 0x5865f2,
  MAIN_STYLE: 1,
  OPTION_STYLE: 1,
  PLAN_STYLE: 3,
  BACK_LABEL: 'Back',
});

export const PLAN_FIELD_NAMES = Object.freeze({
  price: '💰 Monthly price',
  ram: '🧠 RAM',
  cpu: '⚙️ CPU',
  storage: '💾 Storage',
  ddos: '🛡️ DDoS protection',
  location: '🌍 Server location',
  features: '✨ Additional features',
  ticket: '🎫 Ticket channel',
  selectedBy: '👤 Selected by',
});

export const PREVIEW_NOTICE =
  'Preview mode — only you can see this. Nothing is sent to ticket channels.';

export const MENU_UNAVAILABLE =
  'This menu is no longer available. An administrator may have changed or removed it.';
