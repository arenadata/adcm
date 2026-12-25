import { useCallback, useEffect, useMemo } from 'react';
import { useDispatch, useStore } from '@hooks';
import type { AdcmCompareCandidateObject, AdcmConfigCompareCandidate, AdcmConfigCompareSelection } from '@models/adcm';
import type { GetCompareCandidatesArgs } from '@api/adcm/configsCompareCandidates';
import type { LoadEntityConfigurationArgs } from '@store/adcm/entityConfiguration/entityConfiguration.types';
import {
  cleanupCompareSlice,
  getCompareCandidates,
  getLeftConfiguration,
  getRightConfiguration,
} from '@store/adcm/entityConfiguration/compareSlice';

type UseEntityConfigurationsCompareParams = {
  currentCandidateId: number | null;
  currentObjectPath?: AdcmCompareCandidateObject[];
  candidatesArgs: GetCompareCandidatesArgs | null;
  resolveConfigArgs: (
    selection: AdcmConfigCompareSelection,
    candidate?: AdcmConfigCompareCandidate,
  ) => LoadEntityConfigurationArgs | null;
};

export const useEntityConfigurationsCompare = ({
  currentCandidateId,
  currentObjectPath,
  candidatesArgs,
  resolveConfigArgs,
}: UseEntityConfigurationsCompareParams) => {
  const dispatch = useDispatch();
  const leftConfiguration = useStore(({ adcm }) => adcm.entityConfigurationCompare.leftConfiguration);
  const rightConfiguration = useStore(({ adcm }) => adcm.entityConfigurationCompare.rightConfiguration);
  const compareCandidates = useStore(({ adcm }) => adcm.entityConfigurationCompare.compareCandidates);
  const compareCandidatesStatus = useStore(({ adcm }) => adcm.entityConfigurationCompare.compareCandidatesStatus);

  useEffect(() => {
    if (!candidatesArgs) return;
    dispatch(getCompareCandidates(candidatesArgs));
  }, [candidatesArgs, dispatch]);

  useEffect(
    () => () => {
      dispatch(cleanupCompareSlice());
    },
    [currentCandidateId, dispatch],
  );

  const getLeftConfig = useCallback(
    (selection: AdcmConfigCompareSelection, candidate?: AdcmConfigCompareCandidate) => {
      const args = resolveConfigArgs(selection, candidate);
      if (!args) return;
      dispatch(getLeftConfiguration(args));
    },
    [dispatch, resolveConfigArgs],
  );

  const getRightConfig = useCallback(
    (selection: AdcmConfigCompareSelection, candidate?: AdcmConfigCompareCandidate) => {
      const args = resolveConfigArgs(selection, candidate);
      if (!args) return;
      dispatch(getRightConfiguration(args));
    },
    [dispatch, resolveConfigArgs],
  );

  const skipCandidatesEndpoint = candidatesArgs === null;
  const candidatesFailed = compareCandidatesStatus === 'failed';
  const candidatesReady = compareCandidatesStatus === 'succeeded';

  return useMemo(
    () => ({
      leftConfiguration,
      rightConfiguration,
      getLeftConfig,
      getRightConfig,
      compareCandidates: skipCandidatesEndpoint || candidatesFailed ? undefined : compareCandidates,
      currentCandidateId,
      currentObjectPath,
      isCompareAvailable:
        skipCandidatesEndpoint ||
        candidatesFailed ||
        (candidatesReady && compareCandidates.some((candidate) => candidate.configs.length > 0)),
    }),
    [
      leftConfiguration,
      rightConfiguration,
      getLeftConfig,
      getRightConfig,
      skipCandidatesEndpoint,
      candidatesFailed,
      candidatesReady,
      compareCandidates,
      currentCandidateId,
      currentObjectPath,
    ],
  );
};
