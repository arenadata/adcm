import type { AdcmConfigShortView } from './configuration';

export type AdcmCompareObjectType =
  | 'cluster'
  | 'service'
  | 'component'
  | 'provider'
  | 'host'
  | 'config-group'
  | 'config_host_group';

export type AdcmCompareCandidateObject = {
  id: number;
  type: AdcmCompareObjectType;
  name: string;
};

export type AdcmConfigCompareCandidate = {
  objects: AdcmCompareCandidateObject[];
  configs: AdcmConfigShortView[];
};

export type AdcmConfigCompareSelection = {
  configId: number;
  candidateId: number;
};

export const getCompareCandidateLeaf = (candidate: AdcmConfigCompareCandidate): AdcmCompareCandidateObject =>
  candidate.objects[candidate.objects.length - 1];

export const getCompareCandidateId = (candidate: AdcmConfigCompareCandidate): number =>
  getCompareCandidateLeaf(candidate).id;

const findObjectIdByType = (objects: AdcmCompareCandidateObject[], type: AdcmCompareObjectType): number | undefined =>
  objects.find((object) => object.type === type)?.id;

export const getCompareCandidateObjectIds = (candidate: AdcmConfigCompareCandidate) => ({
  clusterId: findObjectIdByType(candidate.objects, 'cluster'),
  serviceId: findObjectIdByType(candidate.objects, 'service'),
  componentId: findObjectIdByType(candidate.objects, 'component'),
  hostProviderId: findObjectIdByType(candidate.objects, 'provider'),
  hostId: findObjectIdByType(candidate.objects, 'host'),
  configGroupId:
    findObjectIdByType(candidate.objects, 'config_host_group') ?? findObjectIdByType(candidate.objects, 'config-group'),
});
