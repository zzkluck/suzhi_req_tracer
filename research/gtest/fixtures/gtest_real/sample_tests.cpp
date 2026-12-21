// Synthetic ADM fixture for TraceWeave GoogleTest research. NOT aviation evidence.
#include <gtest/gtest.h>

namespace adm_fixture {

int ClampAltitude(int value) {
  if (value < 0) return 0;
  if (value > 50000) return 50000;
  return value;
}

bool RaiseAlert(int altitude) { return altitude >= 40000; }

// Fixture: human-reviewed verification annotation is placed BEFORE the macro.
// Each @verifies carries exactly one requirement identifier.
/// @verifies SSY-LLR-003
TEST(AltitudeTest, StepWithinRange) {
  EXPECT_EQ(ClampAltitude(12000), 12000);
}

/// @verifies SSY-LLR-003
/// @verifies SSY-LLR-004
TEST(AltitudeTest, BoundaryAndRobustness) {
  EXPECT_EQ(ClampAltitude(-1), 0);
  EXPECT_EQ(ClampAltitude(50000), 50000);
}

/// @verifies SSY-LLR-005
TEST(AlertTest, RaisesAtThreshold) {
  EXPECT_TRUE(RaiseAlert(40000));
  // Deliberately failing synthetic assertion to exercise failure evidence.
  EXPECT_EQ(ClampAltitude(52000), 52000);
}

/// @verifies SSY-LLR-006
TEST(AlertTest, SkippedCase) {
  GTEST_SKIP() << "synthetic runtime skip: prerequisite data unavailable";
}

// Disabled by GoogleTest naming convention: excluded from normal execution.
/// @verifies SSY-LLR-006
TEST(AlertTest, DISABLED_DisabledCase) {
  EXPECT_TRUE(RaiseAlert(41000));
}

class AlertFixture : public ::testing::Test {
 protected:
  void SetUp() override { altitude_ = 39999; }
  int altitude_{0};
};

/// @verifies SSY-LLR-005
/// @verifies SSY-LLR-007
TEST_F(AlertFixture, DoesNotRaiseBelowThreshold) {
  EXPECT_FALSE(RaiseAlert(altitude_));
  altitude_ = 40000;
  EXPECT_TRUE(RaiseAlert(altitude_));
}

class ParamAltitude : public ::testing::TestWithParam<int> {};

/// @verifies SSY-LLR-003
TEST_P(ParamAltitude, ClampHonorsBoundaries) {
  const int value = GetParam();
  EXPECT_EQ(ClampAltitude(value), value);
}

std::string ParamName(const ::testing::TestParamInfo<int>& info) {
  return "Bound" + std::to_string(info.param);
}

INSTANTIATE_TEST_SUITE_P(BoundaryValues, ParamAltitude,
                         ::testing::Values(0, 50000), ParamName);

// Intentionally unannotated: must surface as a test without verification mapping.
TEST(UnannotatedTest, PassesButHasNoVerificationAnnotation) {
  EXPECT_EQ(ClampAltitude(100), 100);
}

}  // namespace adm_fixture
