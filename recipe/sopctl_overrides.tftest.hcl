# recipe/sopctl_overrides.tftest.hcl — sopctl's own mock-provider plan test.
#
# Ships in the image at /opt/sopctl/pins/sopctl_overrides.tftest.hcl (T027) and
# is copied into the working directory only for the `tf.mock_plan` doctor check
# (research R6): one `run` with `command = plan` and a `mock_provider` for every
# provider the recipe declares, over the generated tfvars.
#
# This stub exists so the image build (which COPYs it into /opt/sopctl/pins/)
# stays green before the real content lands; task T055 replaces it wholesale.