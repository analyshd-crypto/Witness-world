using Test
using TOML
include(joinpath(@__DIR__, "..", "src", "TrionMathValidation.jl"))
using .TrionMathValidation

fixtures = TOML.parsefile(joinpath(@__DIR__, "..", "fixtures.toml"))

@testset "TRION source math validation" begin
    @testset "shared cross-language source vectors" begin
        entropy = fixtures["entropy"]
        @test isapprox(normalized_shannon_entropy(entropy["counts"]), entropy["normalized_entropy"]; rtol=1e-12)
        budget = fixtures["entropy_budget"]
        @test isapprox(entropy_budget(budget["information_gained"], budget["entropy_cost"], budget["threshold"]).ratio,
                       budget["ratio"]; rtol=1e-12)
        prediction = fixtures["prediction"]
        computed = predictive_distribution(prediction["probabilities"], prediction["outcomes"])
        @test isapprox(computed.mean, prediction["mean"]; rtol=1e-12)
        @test isapprox(computed.std_dev, prediction["std_dev"]; rtol=1e-12)
        @test computed.ci95 == prediction["ci95"]
    end

    @testset "L0.5 entropy budget and scale invariance" begin
        reference = entropy_budget(5.0, 2.0, 2.4)
        @test reference.ratio == 2.5
        @test reference.selected
        @test !entropy_budget(5.0, 2.0, 2.5).selected # strict greater-than
        @test !entropy_budget(0.0, 0.0, 1.0).selected
        @test entropy_budget(5.0, 0.0, 1.0).selected

        values = [1.0, 2.0, 7.0, 3.0]
        baseline_entropy = normalized_shannon_entropy(values)
        @test 0.0 <= baseline_entropy <= 1.0
        for scale in (1e-9, 0.125, 3.0, 1e9)
            @test isapprox(normalized_shannon_entropy(values .* scale), baseline_entropy; rtol=1e-12, atol=1e-14)
            scaled = entropy_budget(5.0 * scale, 2.0 * scale, 2.4)
            @test scaled.selected == reference.selected
            @test isapprox(scaled.ratio, reference.ratio; rtol=1e-12, atol=1e-14)
        end
        @test normalized_shannon_entropy([0.0, 0.0]) == 0.0
        @test_throws ArgumentError normalized_shannon_entropy([1.0, -1.0])
        @test_throws ArgumentError entropy_budget(1.0, Inf, 0.0)
    end

    @testset "prediction interval validity and observed coverage" begin
        interval = validate_prediction_interval([-1.0, 4.0]; point=2.0)
        @test interval.width == 5.0
        @test interval.ordered
        @test_throws ArgumentError validate_prediction_interval([NaN, 2.0])
        @test_throws ArgumentError validate_prediction_interval([2.0, 1.0])
        @test_throws ArgumentError validate_prediction_interval([0.0, 1.0]; point=2.0)

        coverage = empirical_coverage([0.0, 1.0], [0.0, 0.4, 1.0, -0.1, 1.1])
        @test coverage.covered == 3
        @test coverage.total == 5
        @test coverage.coverage == 0.6
        @test !coverage.calibration_proven
        @test_throws ArgumentError empirical_coverage([0.0, 1.0], Float64[])
    end

    @testset "caller-weighted predictive distribution" begin
        distribution = predictive_distribution([0.6, 0.4], [10.0, 20.0])
        @test distribution.normalized_probabilities ≈ [0.6, 0.4]
        @test distribution.mean ≈ 14.0
        @test distribution.std_dev ≈ sqrt(24.0)
        @test distribution.ci95 == [10.0, 20.0]
        @test !distribution.empirical_calibration

        scaled = predictive_distribution([6.0, 4.0], [10.0, 20.0])
        @test scaled.mean ≈ distribution.mean
        @test scaled.std_dev ≈ distribution.std_dev
        @test scaled.ci95 == distribution.ci95
        @test_throws ArgumentError predictive_distribution([0.0, 0.0], [1.0, 2.0])
        @test_throws ArgumentError predictive_distribution([0.5], [1.0, 2.0])
    end
end

println("TRION Julia math checks passed; calibration/proof claims remain unverified.")
