# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# not meant as operation error, because in most cases is abnormal situation
from core.errors import OperationError
from core.types import ADCMCoreError


class DefaultFileMissingError(FileNotFoundError):
    # todo set parameter to "unknown" for debug purposes
    def __init__(self, message: str, parameter: str = "unknown"):
        super().__init__(message)
        self.message = message
        self.parameter = parameter


class SecretsError(ADCMCoreError):
    """Failed to process a secret value, e.g. decrypt corrupted ciphertext."""


class ConfigOperationError(OperationError): ...
