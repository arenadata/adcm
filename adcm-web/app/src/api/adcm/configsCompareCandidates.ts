import { httpClient } from '@api/httpClient';
import type { AdcmCompareObjectType, AdcmConfigCompareCandidate } from '@models/adcm';

export type GetCompareCandidatesArgs = {
  objectType: AdcmCompareObjectType;
  objectId: number;
};

export class AdcmConfigsCompareCandidatesApi {
  public static async getCompareCandidates(args: GetCompareCandidatesArgs): Promise<AdcmConfigCompareCandidate[]> {
    const response = await httpClient.post<AdcmConfigCompareCandidate[]>(
      '/api/v2/internal/unstable/configs/compare-candidates/',
      {
        object: {
          type: args.objectType,
          id: args.objectId,
        },
      },
    );

    return response.data;
  }
}
