// createApi：按配置返回 MockApi（离线现跑）或 HttpApi（连真后端）。
import type { ApiClient } from './client';
import type { RealtimeHandlers } from './client';
import { MockApi } from './mock-api';
import { HttpApi } from './http-api';
import { API_MODE, apiBaseURL, wsURLFrom } from '../../config/api-config';

export interface CreateApiOptions {
  mode?: 'mock' | 'http';
  baseURL?: string;
  wsURL?: string;
  token?: string;
  handlers?: RealtimeHandlers;
}

export function createApi(o: CreateApiOptions = {}): ApiClient {
  const handlers = o.handlers || {};
  const mode = o.mode || API_MODE;
  if (mode === 'http') {
    const baseURL = o.baseURL || apiBaseURL();
    const wsURL = o.wsURL || wsURLFrom(baseURL);
    return new HttpApi({ baseURL, wsURL, token: o.token }, handlers);
  }
  return new MockApi(handlers);
}

export * from './types';
export * from './client';
