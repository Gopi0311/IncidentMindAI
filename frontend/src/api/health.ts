import { getHealth } from './client';
import type { HealthResponse } from '../types/incident';

export type { HealthResponse };

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return getHealth({ signal });
}
