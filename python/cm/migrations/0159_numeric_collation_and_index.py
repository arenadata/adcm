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

from django.db import migrations, models
from django.db.models.functions import Collate

# ICU collation with numeric ordering (`kn` = colNumeric) and the matching index for natural host sorting.
CREATE_NUMERIC_COLLATION = """CREATE COLLATION IF NOT EXISTS "numeric" (provider = icu, locale = 'en-u-kn-true');"""


class Migration(migrations.Migration):
    dependencies = [
        ("cm", "0158_remove_bound_to"),
    ]

    operations = [
        migrations.RunSQL(sql=CREATE_NUMERIC_COLLATION, reverse_sql=migrations.RunSQL.noop),
        migrations.AddIndex(
            model_name="host",
            index=models.Index(
                Collate("fqdn", "numeric"),
                name="cm_host_fqdn_numeric_idx",
            ),
        ),
    ]
