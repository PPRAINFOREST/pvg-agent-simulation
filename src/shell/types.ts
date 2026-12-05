// Shell 依赖与上下文：core 服务 + 各 UI 控制器。
import type { HostPort } from '../host';
import type { VenueConfig } from '../config/venue.types';
import type { ApiClient } from '../core/api/client';
import type { AiController } from '../core/ai';
import type { SocialController } from '../core/social';
import type { MapController } from '../core/map';
import type { AppState } from './app-state';
import type { RailController } from './rail-controller';
import type { TopbarController } from './topbar-controller';
import type { SideController } from './side-controller';
import type { OpsController } from './ops-controller';
import type { OverlayController } from './overlay-controller';
import type { OnboardController } from './onboard-controller';
import type { WardrobeController } from './wardrobe-controller';
import type { FocusCardController } from './focus-card-controller';

export interface CoreServices {
  host: HostPort;
  venue: VenueConfig;
  api: ApiClient;
  ai: AiController;
  social: SocialController;
  map: MapController;
  state: AppState;
}

export interface ShellContext extends CoreServices {
  rail: RailController;
  topbar: TopbarController;
  side: SideController;
  ops: OpsController;
  overlay: OverlayController;
  onboard: OnboardController;
  wardrobe: WardrobeController;
  focusCard: FocusCardController;
}
