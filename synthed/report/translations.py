"""Internationalization strings for SynthEd reports."""

from __future__ import annotations

from .chart_data import ENROLLMENT_COLUMNS, ENROLLMENT_NOTE

# Headings of the enrollment table, in the order of chart_data.enrollment_cells().
ENROLLMENT_HEADINGS: dict[str, tuple[str, ...]] = {
    "en": ENROLLMENT_COLUMNS,
    "tr": (
        "Dönem", "Kayıtlı", "Kayıt yenilemeyen", "Ayrılan", "Kaydı silinen",
        "Geri dönen", "Güncel bırakma", "En az bir kez ayrılan",
    ),
}

TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": {
        # Section headings
        "title": "SynthEd Report",
        "executive_summary": "Executive Summary",
        "population_demographics": "Population Demographics",
        "simulation_results": "Simulation Results",
        "validation_report": "Validation Report",
        "configuration": "Configuration",
        # Metadata
        "generated_on": "Generated on",
        "version": "Version",
        "students": "Students",
        "seed": "Seed",
        "semesters": "Semesters",
        "duration": "Duration",
        "seconds": "seconds",
        # KPI labels
        "dropout_rate": "Dropout Rate",
        "mean_engagement": "Final-Week Engagement (retained students, mean)",
        "mean_gpa": "Mean Cumulative GPA (students with a grade)",
        "validation_passed": "Validation Checks Passed",
        # Demographics
        "age_distribution": "Age Distribution",
        "gender_distribution": "Gender Distribution",
        "employment_rate": "Employment Status (students)",
        "male": "Male",
        "female": "Female",
        "employed": "Employed",
        "not_employed": "Not Employed",
        # Enrollment table
        "enrollment_caption": "Enrollment at semester close",
        "enrollment_note": ENROLLMENT_NOTE,
        # Simulation chart titles
        "dropout_timeline": "Dropout Timeline",
        "engagement_distribution": "Final-Week Engagement of Retained Students",
        "gpa_distribution": "Cumulative GPA Distribution",
        # Chart notes
        "chart_approximate": (
            "Approximation: a normal curve shaped from the mean and standard deviation "
            "in the report, not the simulated values."
        ),
        "chart_not_recorded": "Not recorded in this report",
        "chart_no_data": "No data",
        "employment_note": (
            "Employed: an employment intensity of at least {threshold} in the model. "
            "This is a marker inside the model, not a measure of real employment status."
        ),
        "gpa_note": (
            "Cumulative GPA is the mean of the graded items of students who have at least one. "
            "Course outcomes follow separate rules, so the chart has no pass or distinction line."
        ),
        "validation_radar": "Validation Radar",
        # Validation table headers
        "test_name": "Test Name",
        "metric": "Metric",
        "synthetic_value": "Synthetic Value",
        "reference_value": "Reference Value",
        "p_value": "p-value",
        "result": "Result",
        "pass": "Pass",
        "fail": "Fail",
        "passed_of_total": "{passed} / {total} passed",
        "not_assessed": "Not assessed",
        "assessment_coverage": "{not_assessed} not assessed; {total} total checks",
        "validation_level": "Validation level",
        "level_passed": "Passed",
        "level_failed": "Failed",
        "level_total": "Total",
        "level_1": "Marginal distributions",
        "level_2": "Correlation structure",
        "level_3": "Temporal coherence",
        "level_4": "Privacy",
        "level_5": "Backstory",
        "radar_assessed_only": "The radar includes assessed checks only; unassessed checks are excluded from its scores.",
        # Config group labels
        "demographics": "Demographics",
        "academic": "Academic",
        "risk_factors": "Risk Factors",
        "grading": "Grading",
        "institutional": "Institutional",
        # Table column headers
        "parameter": "Parameter",
        "value": "Value",
        "count": "Count",
        "week": "Week",
        "final_engagement": "Final Engagement",
        "cumulative_gpa": "Cumulative GPA",
        "cumulative_dropout": "Cumulative Dropout",
        # Chart axis labels
        "age": "Age",
        "mean": "Mean",
        # Config parameter labels
        "age_mean": "Age (mean)",
        "age_std": "Age (std)",
        "gender_dist": "Gender Distribution",
        "employment_intensity": "Employment Intensity (mean)",
        "family_responsibility": "Family Responsibility (mean)",
        "prior_gpa": "Prior GPA (mean)",
        "digital_literacy": "Digital Literacy (mean)",
        "self_regulation": "Self Regulation (mean)",
        "motivation_dist": "Motivation Distribution",
        "financial_stress": "Financial Stress (mean)",
        "self_efficacy": "Self Efficacy (mean)",
        "base_dropout_risk": "Base Dropout Risk (mean)",
        "base_engagement": "Base Engagement (mean)",
        # Radar chart label for checks without a validation level
        "radar_other": "Other",
    },
    "tr": {
        # Section headings
        "title": "SynthEd Raporu",
        "executive_summary": "Yönetici Özeti",
        "population_demographics": "Popülasyon Demografisi",
        "simulation_results": "Simülasyon Sonuçları",
        "validation_report": "Doğrulama Raporu",
        "configuration": "Yapılandırma",
        # Metadata
        "generated_on": "Oluşturulma tarihi",
        "version": "Sürüm",
        "students": "Öğrenci",
        "seed": "Tohum",
        "semesters": "Dönem",
        "duration": "Süre",
        "seconds": "saniye",
        # KPI labels
        "dropout_rate": "Bırakma Oranı",
        "mean_engagement": "Son Hafta Katılımı (devam eden öğrenciler, ortalama)",
        "mean_gpa": "Ortalama Kümülatif GPA (notu olan öğrenciler)",
        "validation_passed": "Geçen Doğrulama Kontrolleri",
        # Demographics
        "age_distribution": "Yaş Dağılımı",
        "gender_distribution": "Cinsiyet Dağılımı",
        "employment_rate": "İstihdam Durumu (öğrenci sayısı)",
        "male": "Erkek",
        "female": "Kadın",
        "employed": "Çalışan",
        "not_employed": "Çalışmayan",
        # Enrollment table
        "enrollment_caption": "Dönem sonunda kayıt durumu",
        "enrollment_note": (
            "Güncel bırakma, dönem sonunda kayıtlı olmayan herkesi sayar. "
            "İki yüzde de başlangıçtaki öğrenci sayısına göre hesaplanır. "
            "Geri dönüşler olay olarak sayılır ve aynı dönemdeki bir ayrılmayla çakışabilir. "
            "Bırakma zamanlaması yalnız kayıtlı olmayan ve ayrılma haftası gözlenen öğrencileri kapsar."
        ),
        # Simulation chart titles
        "dropout_timeline": "Bırakma Zaman Çizelgesi",
        "engagement_distribution": "Devam Eden Öğrencilerin Son Hafta Katılımı",
        "gpa_distribution": "Kümülatif GPA Dağılımı",
        # Chart notes
        "chart_approximate": (
            "Yaklaşık gösterim: simüle edilen değerler değil, rapordaki ortalama ve "
            "standart sapmadan üretilen normal eğri."
        ),
        "chart_not_recorded": "Bu raporda kayıtlı değil",
        "chart_no_data": "Veri yok",
        "employment_note": (
            "Çalışan: modelde istihdam yoğunluğu en az {threshold} olan öğrenci. "
            "Bu, modelin kendi göstergesidir; gerçek istihdam durumunun ölçümü değildir."
        ),
        "gpa_note": (
            "Kümülatif GPA, en az bir notu olan öğrencilerin notlandırılmış ögelerinin ortalamasıdır. "
            "Ders sonuçları ayrı kurallarla belirlendiği için grafikte geçme veya üstün başarı çizgisi yoktur."
        ),
        "validation_radar": "Doğrulama Radarı",
        # Validation table headers
        "test_name": "Test Adı",
        "metric": "Metrik",
        "synthetic_value": "Sentetik Değer",
        "reference_value": "Referans Değer",
        "p_value": "p-değeri",
        "result": "Sonuç",
        "pass": "Geçti",
        "fail": "Kaldı",
        "passed_of_total": "{passed} / {total} geçti",
        "not_assessed": "Değerlendirilemedi",
        "assessment_coverage": "{not_assessed} değerlendirilemedi; toplam {total} kontrol",
        "validation_level": "Doğrulama düzeyi",
        "level_passed": "Geçti",
        "level_failed": "Kaldı",
        "level_total": "Toplam",
        "level_1": "Marjinal dağılımlar",
        "level_2": "Korelasyon yapısı",
        "level_3": "Zamansal tutarlılık",
        "level_4": "Mahremiyet",
        "level_5": "Arka plan öyküsü",
        "radar_assessed_only": "Radar yalnız değerlendirilen kontrolleri içerir; değerlendirilemeyenler puanlara dahil edilmez.",
        # Config group labels
        "demographics": "Demografik",
        "academic": "Akademik",
        "risk_factors": "Risk Faktörleri",
        "grading": "Notlandırma",
        "institutional": "Kurumsal",
        # Table column headers
        "parameter": "Parametre",
        "value": "Değer",
        "count": "Sayı",
        "week": "Hafta",
        "final_engagement": "Son Katılım",
        "cumulative_gpa": "Kümülatif GPA",
        "cumulative_dropout": "Kümülatif Bırakma",
        # Chart axis labels
        "age": "Yaş",
        "mean": "Ortalama",
        # Config parameter labels
        "age_mean": "Yaş (ortalama)",
        "age_std": "Yaş (std)",
        "gender_dist": "Cinsiyet Dağılımı",
        "employment_intensity": "İstihdam Yoğunluğu (ortalama)",
        "family_responsibility": "Aile Sorumluluğu (ortalama)",
        "prior_gpa": "Önceki GPA (ortalama)",
        "digital_literacy": "Dijital Okuryazarlık (ortalama)",
        "self_regulation": "Öz Düzenleme (ortalama)",
        "motivation_dist": "Motivasyon Dağılımı",
        "financial_stress": "Finansal Stres (ortalama)",
        "self_efficacy": "Öz Yeterlilik (ortalama)",
        "base_dropout_risk": "Temel Terk Riski (ortalama)",
        "base_engagement": "Temel Katılım (ortalama)",
        # Radar chart label for checks without a validation level
        "radar_other": "Diğer",
    },
}
