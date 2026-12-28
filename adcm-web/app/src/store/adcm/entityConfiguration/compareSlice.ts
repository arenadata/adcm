import type { AdcmConfigCompareCandidate, AdcmFullConfigurationInfo } from '@models/adcm';
import { createAsyncThunk } from '@store/redux';
import type { RequestError } from '@api';
import { AdcmConfigsCompareCandidatesApi } from '@api/adcm/configsCompareCandidates';
import type { GetCompareCandidatesArgs } from '@api/adcm/configsCompareCandidates';
import { showError } from '@store/notificationsSlice';
import { getErrorMessage } from '@utils/httpResponseUtils';
import { createSlice } from '@reduxjs/toolkit';
import type { LoadEntityConfigurationArgs } from './entityConfiguration.types';
import { ApiRequests } from './entityConfiguration.constants';

export type CompareCandidatesStatus = 'idle' | 'loading' | 'succeeded' | 'failed';

type AdcmEntityCompareConfigurationsState = {
  leftConfiguration: AdcmFullConfigurationInfo | null;
  rightConfiguration: AdcmFullConfigurationInfo | null;
  isLeftLoading: boolean;
  isRightLoading: boolean;
  compareCandidates: AdcmConfigCompareCandidate[];
  compareCandidatesStatus: CompareCandidatesStatus;
  isCompareCandidatesLoading: boolean;
  compareCandidatesRequestId: string | null;
  leftConfigRequestId: string | null;
  rightConfigRequestId: string | null;
};

const loadConfiguration = createAsyncThunk(
  'adcm/entityCompareConfigurations/loadConfiguration',
  async ({ entityType, args }: LoadEntityConfigurationArgs, thunkAPI) => {
    try {
      const requests = ApiRequests[entityType];
      const [config, schema] = await Promise.all([requests.getConfig(args), requests.getConfigSchema(args)]);
      return { config, schema };
    } catch (error) {
      thunkAPI.dispatch(showError({ message: getErrorMessage(error as RequestError) }));
      return thunkAPI.rejectWithValue(error);
    }
  },
);

const getLeftConfiguration = createAsyncThunk(
  'adcm/entityCompareConfigurations/getLeftConfiguration',
  async (arg: LoadEntityConfigurationArgs, thunkAPI) => {
    return thunkAPI.dispatch(loadConfiguration(arg)).unwrap();
  },
);

const getRightConfiguration = createAsyncThunk(
  'adcm/entityCompareConfigurations/getRightConfiguration',
  async (arg: LoadEntityConfigurationArgs, thunkAPI) => {
    return thunkAPI.dispatch(loadConfiguration(arg)).unwrap();
  },
);

const getCompareCandidates = createAsyncThunk(
  'adcm/entityCompareConfigurations/getCompareCandidates',
  async (args: GetCompareCandidatesArgs, thunkAPI) => {
    try {
      return await AdcmConfigsCompareCandidatesApi.getCompareCandidates(args);
    } catch (error) {
      thunkAPI.dispatch(showError({ message: getErrorMessage(error as RequestError) }));
      return thunkAPI.rejectWithValue(error);
    }
  },
);

const createInitialState = (): AdcmEntityCompareConfigurationsState => ({
  leftConfiguration: null,
  rightConfiguration: null,
  isLeftLoading: false,
  isRightLoading: false,
  compareCandidates: [],
  compareCandidatesStatus: 'idle',
  isCompareCandidatesLoading: false,
  compareCandidatesRequestId: null,
  leftConfigRequestId: null,
  rightConfigRequestId: null,
});

const entityConfigurationsCompareSlice = createSlice({
  name: 'adcm/entityCompareConfigurations',
  initialState: createInitialState(),
  reducers: {
    cleanupCompareSlice() {
      return createInitialState();
    },
  },
  extraReducers: (builder) => {
    builder.addCase(getLeftConfiguration.pending, (state, action) => {
      state.isLeftLoading = true;
      state.leftConfigRequestId = action.meta.requestId;
      state.leftConfiguration = null;
    });
    builder.addCase(getLeftConfiguration.fulfilled, (state, action) => {
      if (action.meta.requestId !== state.leftConfigRequestId) return;

      const {
        config: {
          config: configurationData,
          adcmMeta: attributes,
          id,
          creationTime,
          description,
          isCurrent,
          createdBy,
        },
        schema,
      } = action.payload;
      // https://github.com/microsoft/TypeScript/issues/34933
      // eslint-disable-next-line @typescript-eslint/ban-ts-comment
      // @ts-ignore
      state.leftConfiguration = {
        id,
        creationTime,
        description,
        isCurrent,
        createdBy,
        configuration: {
          configurationData,
          attributes,
          schema,
        },
      };

      state.isLeftLoading = false;
    });
    builder.addCase(getLeftConfiguration.rejected, (state, action) => {
      if (action.meta.requestId !== state.leftConfigRequestId) return;
      state.leftConfiguration = null;
      state.isLeftLoading = false;
    });
    builder.addCase(getRightConfiguration.pending, (state, action) => {
      state.isRightLoading = true;
      state.rightConfigRequestId = action.meta.requestId;
      state.rightConfiguration = null;
    });
    builder.addCase(getRightConfiguration.fulfilled, (state, action) => {
      if (action.meta.requestId !== state.rightConfigRequestId) return;

      const {
        config: {
          config: configurationData,
          adcmMeta: attributes,
          id,
          creationTime,
          createdBy,
          description,
          isCurrent,
        },
        schema,
      } = action.payload;

      state.rightConfiguration = {
        id,
        creationTime,
        description,
        isCurrent,
        createdBy,
        configuration: {
          configurationData,
          attributes,
          schema,
        },
      };

      state.isRightLoading = false;
    });
    builder.addCase(getRightConfiguration.rejected, (state, action) => {
      if (action.meta.requestId !== state.rightConfigRequestId) return;
      state.rightConfiguration = null;
      state.isRightLoading = false;
    });
    builder.addCase(getCompareCandidates.pending, (state, action) => {
      state.isCompareCandidatesLoading = true;
      state.compareCandidatesStatus = 'loading';
      state.compareCandidatesRequestId = action.meta.requestId;
    });
    builder.addCase(getCompareCandidates.fulfilled, (state, action) => {
      if (action.meta.requestId !== state.compareCandidatesRequestId) return;
      state.compareCandidates = action.payload;
      state.compareCandidatesStatus = 'succeeded';
      state.isCompareCandidatesLoading = false;
    });
    builder.addCase(getCompareCandidates.rejected, (state, action) => {
      if (action.meta.requestId !== state.compareCandidatesRequestId) return;
      state.compareCandidates = [];
      state.compareCandidatesStatus = 'failed';
      state.isCompareCandidatesLoading = false;
    });
  },
});

const { cleanupCompareSlice } = entityConfigurationsCompareSlice.actions;
export { getRightConfiguration, getLeftConfiguration, getCompareCandidates, cleanupCompareSlice };
export default entityConfigurationsCompareSlice.reducer;
